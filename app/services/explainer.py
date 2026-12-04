import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Protocol

from app.integrations.ai.ollama import Generated, OllamaError
from app.integrations.filesystem import read_head
from app.services.models.artifact import Artifact
from app.services.models.explanation import (
    ArtifactExplanation,
    ExplainerState,
    ExplainerStatus,
    Explanation,
    ExplanationState,
)
from app.services.models.settings import AISettings, Settings
from app.services.repositories.explanations import ExplanationRepository
from app.services.rules.classify import decode_text
from app.services.rules.explanations import (
    MAX_FILE_SIZES,
    InvalidAnswerError,
    answer_schema,
    build_prompt,
    find_code,
    find_prompt_version,
    find_skip_reason,
    make_excerpt,
    read_answer,
)
from app.services.rules.redact import hide_secrets

logger = logging.getLogger(__name__)

# Keep the computer usable: AI only runs when nothing else needs the CPU
IDLE_SECONDS = 10  # CPU under max_cpu_percent this long before an answer starts
BUSY_PERCENT = 80  # an answer stops if other programs use more CPU than this...
BUSY_SECONDS = 3  # ...for this long
MEMORY_MARGIN = 1.5  # free memory needed to load the model, times its size
CHECK_SECONDS = 1.0
RETRY_SECONDS = 60  # when Ollama isn't ready or nothing is waiting
OLLAMA_PROCESS = "ollama"

# Small context and answer: measured 32 s per script, against 233 s with Ollama's defaults and thinking on
KEEP_ALIVE = "1m"  # Ollama frees the model's memory a minute after the last answer
OPTIONS = {"num_ctx": 4096, "num_predict": 300, "temperature": 0}


class AIModel(Protocol):
    def list_models(self) -> dict[str, int]: ...
    def list_loaded(self) -> list[str]: ...
    def generate(
        self,
        *,
        model: str,
        prompt: str,
        schema: dict[str, Any],
        options: dict[str, Any],
        keep_alive: str,
        should_stop: Callable[[], bool],
    ) -> Generated | None: ...


class Monitor(Protocol):
    def cpu_percent(self, *, excluding: str | None = None) -> float: ...
    def cpu_count(self) -> int: ...
    def available_memory(self) -> int: ...
    def on_battery(self) -> bool: ...


class Explainer:
    """Explains scripts and wrappers with a local AI model, one at a time, only while the computer is idle.

    Runs in its own thread, the only one that writes explanations. The DB is the queue: the next file is
    the newest one with no explanation, so edits, deletes and restarts need no extra code.
    """

    def __init__(
        self,
        *,
        explanations: ExplanationRepository,
        connect: Callable[[str], AIModel],
        monitor: Monitor,
        settings: Settings,
    ) -> None:
        self._explanations = explanations
        self._connect = connect
        self._monitor = monitor
        self._skip_hashes: set[str] = set()  # unreadable or changed files: the next scan updates them

        self._lock = Lock()  # guards everything below, read by the API thread
        self._settings = settings
        self._stop = Event()
        self._wake = Event()  # new settings or stop: stop waiting and look again
        self._thread: Thread | None = None
        self._status = ExplainerStatus(state=ExplainerState.STOPPED, reason=None, model=None, waiting=0, current=None)

    def start(self) -> None:
        with self._lock:
            self._stop.clear()
            self._thread = Thread(target=self._run, name="explainer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop after the current step. An answer in progress is dropped."""
        self._stop.set()
        self._wake.set()

    def join(self) -> None:
        if self._thread is not None:
            self._thread.join()

    def use_settings(self, settings: Settings) -> None:
        with self._lock:
            self._settings = settings
        self._wake.set()

    def status(self) -> ExplainerStatus:
        with self._lock:
            return self._status

    def find_explanation(self, artifact: Artifact) -> ArtifactExplanation:
        """The explanation for this artifact's content with the current model and prompt, or why there's none."""
        with self._lock:
            settings = self._settings
        skip_reason = "AI is off in the config" if settings.ai is None else find_skip_reason(artifact)
        if settings.ai is None or skip_reason is not None or artifact.hash is None:
            return ArtifactExplanation(state=ExplanationState.SKIPPED, reason=skip_reason, explanation=None)

        explanation = self._explanations.get(artifact.hash, settings.ai.model, find_prompt_version(settings.topics))
        if explanation is None:
            return ArtifactExplanation(state=ExplanationState.WAITING, reason=None, explanation=None)
        if explanation.answer is None:
            return ArtifactExplanation(state=ExplanationState.FAILED, reason=explanation.error, explanation=explanation)
        return ArtifactExplanation(state=ExplanationState.READY, reason=None, explanation=explanation)

    def explain_again(self, artifact: Artifact) -> ArtifactExplanation:
        """Drop the saved explanation, so the file waits for a new one. A skipped file stays skipped."""
        with self._lock:
            settings = self._settings
        found = self.find_explanation(artifact)
        if settings.ai is None or artifact.hash is None or found.state == ExplanationState.SKIPPED:
            return found
        self._explanations.delete(artifact.hash, settings.ai.model, find_prompt_version(settings.topics))
        self._wake.set()
        return self.find_explanation(artifact)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            with self._lock:
                settings = self._settings
            try:
                self._step(settings)
            except Exception as error:  # keep the thread alive, the error goes into the status
                logger.error("Explanation failed: %s", error, exc_info=error)
                self._set_status(ExplainerState.NOT_READY, str(error), settings)
                self._wake.wait(RETRY_SECONDS)
        self._set_status(ExplainerState.STOPPED, None, None)

    def _step(self, settings: Settings) -> None:
        """Explain the next file, or wait."""
        ai = settings.ai
        if ai is None:
            self._set_status(ExplainerState.OFF, None, settings)
            self._wake.wait()
            return

        # Check: Ollama is ready
        model = self._connect(ai.url)
        try:
            sizes = model.list_models()
        except OllamaError as error:
            self._wait(ExplainerState.NOT_READY, f"{error}. Is Ollama running?", settings)
            return
        if ai.model not in sizes:
            self._wait(ExplainerState.NOT_READY, f"model not pulled: run `ollama pull {ai.model}`", settings)
            return

        # Check: Something to explain
        prompt_version = find_prompt_version(settings.topics)
        artifact, waiting = self._explanations.find_next(ai.model, prompt_version, self._skip_hashes)
        if artifact is None or artifact.hash is None:  # find_next only returns files with a hash
            self._wait(ExplainerState.DONE, None, settings, waiting=0)
            return

        # Check: The computer is idle
        if not self._wait_until_idle(ai, model, sizes[ai.model], settings, waiting):
            return

        path = artifact.root / artifact.relative_path
        text = self._read(path, artifact.hash, MAX_FILE_SIZES[artifact.kind])
        code = None if text is None else find_code(artifact.kind, text)
        if code is None:
            self._skip_hashes.add(artifact.hash)
            return
        self._set_status(ExplainerState.EXPLAINING, None, settings, waiting=waiting, current=path)
        self._explain(artifact, artifact.hash, code, model, settings)

    def _explain(self, artifact: Artifact, file_hash: str, text: str, model: AIModel, settings: Settings) -> None:
        ai = settings.ai
        if ai is None:
            return
        excerpt = make_excerpt(hide_secrets(text))
        options = OPTIONS | {"num_thread": max(1, self._monitor.cpu_count() // 2)}  # leave half for the user
        busy_checks = 0

        def should_stop() -> bool:
            nonlocal busy_checks
            busy = self._monitor.cpu_percent(excluding=OLLAMA_PROCESS) > BUSY_PERCENT
            busy_checks = busy_checks + 1 if busy else 0
            on_battery = ai.pause_on_battery and self._monitor.on_battery()
            return self._stop.is_set() or on_battery or busy_checks * CHECK_SECONDS >= BUSY_SECONDS

        generated = model.generate(
            model=ai.model,
            prompt=build_prompt(artifact, excerpt, settings.topics),
            schema=answer_schema(settings.topics),
            options=options,
            keep_alive=KEEP_ALIVE,
            should_stop=should_stop,
        )
        if generated is None:
            logger.info("Explanation stopped, the computer got busy: %s", artifact.relative_path.name)
            return

        answer, error = None, None
        try:
            answer = read_answer(generated.text, excerpt, settings.topics)
        except InvalidAnswerError as invalid:
            error = str(invalid)
        self._explanations.save(
            Explanation(
                hash=file_hash,
                model=ai.model,
                prompt_version=find_prompt_version(settings.topics),
                answer=answer,
                error=error,
                seconds=generated.seconds,
                created_at=datetime.now(UTC),
            )
        )
        outcome = "explained" if answer else f"failed ({error})"
        logger.info("AI %s %s in %.0fs", outcome, artifact.relative_path.name, generated.seconds)

    def _wait_until_idle(
        self, ai: AISettings, model: AIModel, model_size: int, settings: Settings, waiting: int
    ) -> bool:
        """`False` if stopped or settings changed while waiting."""
        needed = max(1, round(IDLE_SECONDS / CHECK_SECONDS))
        idle_checks = 0
        while idle_checks < needed:
            reason = self._find_busy_reason(ai, model, model_size)
            idle_checks = 0 if reason else idle_checks + 1
            if reason:
                self._set_status(ExplainerState.WAITING_FOR_IDLE, reason, settings, waiting=waiting)
            if self._wake.wait(CHECK_SECONDS):
                return False
        return True

    def _find_busy_reason(self, ai: AISettings, model: AIModel, model_size: int) -> str | None:
        if ai.pause_on_battery and self._monitor.on_battery():
            return "on battery"
        cpu = self._monitor.cpu_percent()
        if cpu >= ai.max_cpu_percent:
            return f"CPU at {cpu:.0f}%, waiting for under {ai.max_cpu_percent:.0f}%"
        loaded = ai.model in model.list_loaded()
        if not loaded and self._monitor.available_memory() < model_size * MEMORY_MARGIN:
            return "not enough free memory to load the model"
        return None

    def _read(self, path: Path, file_hash: str, max_size: int) -> str | None:
        """The file's text, if it's still what the DB says. `None` skips it until the next scan updates it."""
        try:
            data = read_head(path, max_size + 1)
        except OSError:
            data = b""
        text = decode_text(data)
        if hashlib.sha256(data).hexdigest() != file_hash or text is None:
            self._skip_hashes.add(file_hash)
            return None
        return text

    def _wait(self, state: ExplainerState, reason: str | None, settings: Settings, waiting: int = 0) -> None:
        self._set_status(state, reason, settings, waiting=waiting)
        self._wake.wait(RETRY_SECONDS)

    def _set_status(
        self,
        state: ExplainerState,
        reason: str | None,
        settings: Settings | None,
        *,
        waiting: int = 0,
        current: Path | None = None,
    ) -> None:
        model = settings.ai.model if settings and settings.ai else None
        with self._lock:
            self._status = ExplainerStatus(state=state, reason=reason, model=model, waiting=waiting, current=current)
