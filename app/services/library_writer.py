import logging
from pathlib import PurePosixPath
from threading import Event, Lock, Thread
from uuid import UUID

from app.integrations.git import GitConflictError, GitError, GitRepo, is_git_installed
from app.integrations.library import INDEX_PATH, MANIFEST_PATH
from app.services.errors import GitMissingError, InvalidLibraryError, LibraryConflictError, UnknownLibraryRunError
from app.services.models.library import (
    LibraryRun,
    ManifestEntry,
    Plan,
    PlanAction,
    PlannedFile,
    WriterState,
    WriterStatus,
)
from app.services.models.settings import Settings
from app.services.repositories.explanations import ExplanationRepository
from app.services.repositories.library import LibraryRepository
from app.services.rules.explanations import find_prompt_version
from app.services.rules.library import RUN_TRAILER, UNDO_TRAILER, build_index, describe_run, describe_undo

logger = logging.getLogger(__name__)


class LibraryWriter:
    """Carries out reviewed plans: copies files into the library and commits them, one run at a time.

    Only writes inside the library. A run is one git commit, so undoing it is a `git revert`.
    """

    def __init__(self, explanations: ExplanationRepository, settings: Settings) -> None:
        self._explanations = explanations
        self._settings = settings
        self._lock = Lock()  # one run or undo at a time
        self._thread: Thread | None = None
        self._stopping = Event()
        self._status = _idle(WriterState.READY, None)

    def use_settings(self, settings: Settings) -> None:
        """For the next run. A run in progress keeps its settings."""
        with self._lock:
            self._settings = settings

    def status(self) -> WriterStatus:
        with self._lock:
            if self._status.state == WriterState.READY and not is_git_installed():
                return _idle(WriterState.NO_GIT, "Install git to write the library: https://git-scm.com/downloads")
            return self._status

    def start_run(self, plan: Plan) -> None:
        """Copy the plan's files in the background. Refused if a run is in progress or the library changed since."""
        with self._lock:
            self._require_idle()
            repo = GitRepo(self._settings.library_path)
            if plan.library_path != self._settings.library_path or repo.head() != plan.library_commit:
                raise LibraryConflictError("The library changed since this plan: make a new one")
            files = [file for file in plan.files if file.action in (PlanAction.COPY, PlanAction.UPDATE)]
            self._status = WriterStatus(
                state=WriterState.COPYING, reason=None, plan_id=plan.id, done=0, total=len(files)
            )
            self._thread = Thread(target=self._run, args=(plan.id, files, self._settings), name="library-writer")
            self._thread.start()

    def undo(self, commit: str) -> str:
        """Revert a run in a new commit, returned. The manifest reverts with it."""
        with self._lock:
            self._require_idle()
            repo = GitRepo(self._settings.library_path)
            run = _find_run(repo, commit)
            if run.undone:
                raise LibraryConflictError(f"Run {run.commit} is already undone")
            if repo.has_changes():
                raise LibraryConflictError(
                    "Library files changed since the last commit: commit or undo your edits first"
                )
            try:
                undo_commit = repo.revert(run.commit, describe_undo(run.message, run.commit))
            except GitConflictError as error:
                raise LibraryConflictError("A later run changed the same files: undo it first") from error
            logger.info("Library run undone: %s", run.message)
            return undo_commit

    def list_runs(self) -> list[LibraryRun]:
        """Newest first, from the library's git log."""
        with self._lock:
            repo = GitRepo(self._settings.library_path)
        return _list_runs(repo)

    def stop(self) -> None:
        """Stop a run between files. What's written so far is committed."""
        self._stopping.set()

    def join(self) -> None:
        thread = self._thread
        if thread is not None:
            thread.join()

    def _require_idle(self) -> None:
        if not is_git_installed():
            raise GitMissingError("Install git to write the library: https://git-scm.com/downloads")
        if self._thread is not None and self._thread.is_alive():
            raise LibraryConflictError("A library run is in progress")

    def _run(self, plan_id: UUID, files: list[PlannedFile], settings: Settings) -> None:
        library = LibraryRepository(settings.library_path)
        repo = GitRepo(settings.library_path)
        reason = None
        try:
            repo.init()
            manifest = library.load_manifest()
            copied, updated, skipped = [], [], 0
            for file in files:
                if self._stopping.is_set():
                    break
                skip_reason = _write(library, manifest, file)
                if skip_reason is not None:
                    skipped += 1
                    logger.warning("Library run skipped %s: %s", file.source, skip_reason)
                else:
                    (copied if file.action == PlanAction.COPY else updated).append(file)
                self._add_progress()

            written = [*copied, *updated]
            if written:
                library.save_manifest(manifest)
                library.write_index(build_index(manifest, self._load_summaries(manifest, settings)))
                paths = [file.target for file in written if file.target is not None]
                message = describe_run(len(copied), len(updated), skipped, plan_id)
                repo.commit([*paths, MANIFEST_PATH, INDEX_PATH], message)
            logger.info("Library run done: %d copied, %d updated, %d skipped", len(copied), len(updated), skipped)
        except (GitError, OSError, InvalidLibraryError) as error:
            reason = f"The last run failed: {error}"
            logger.exception("Library run failed")
        finally:
            with self._lock:
                self._status = _idle(WriterState.READY, reason)

    def _add_progress(self) -> None:
        with self._lock:
            status = self._status
            self._status = WriterStatus(
                state=status.state, reason=None, plan_id=status.plan_id, done=status.done + 1, total=status.total
            )

    def _load_summaries(self, manifest: dict[PurePosixPath, ManifestEntry], settings: Settings) -> dict[str, str]:
        """The AI's summary of each library file, by hash. Empty if AI is off."""
        if settings.ai is None:
            return {}
        hashes = [entry.hash for entry in manifest.values()]
        answers = self._explanations.list_ready(hashes, settings.ai.model, find_prompt_version(settings.topics))
        return {file_hash: answer.summary for file_hash, answer in answers.items()}


def _write(library: LibraryRepository, manifest: dict[PurePosixPath, ManifestEntry], file: PlannedFile) -> str | None:
    """Copy one planned file and record it in `manifest`. Why it was skipped, or `None`."""
    if file.target is None or file.hash is None:
        return "not placed in the plan"
    entry = manifest.get(file.target)
    if file.action == PlanAction.UPDATE:
        if entry is None or library.find_hash(file.target) != entry.hash:
            return "you edited the library copy since the plan"
    elif library.exists(file.target):
        return "a file took its place in the library since the plan"
    try:
        if not library.copy(file.source, file.target, file.hash):
            return "changed since the plan"
    except OSError as error:
        return f"can't be copied: {error}"
    manifest[file.target] = ManifestEntry(artifact_id=file.artifact_id, source=file.source, hash=file.hash)
    return None


def _idle(state: WriterState, reason: str | None) -> WriterStatus:
    return WriterStatus(state=state, reason=reason, plan_id=None, done=0, total=0)


def _list_runs(repo: GitRepo) -> list[LibraryRun]:
    try:
        commits = repo.log([RUN_TRAILER, UNDO_TRAILER])
    except GitError:  # no git: no runs either
        return []
    undone = {commit.trailers[UNDO_TRAILER] for commit in commits if UNDO_TRAILER in commit.trailers}
    return [
        LibraryRun(
            commit=commit.sha,
            created_at=commit.created_at,
            message=commit.subject,
            plan_id=UUID(commit.trailers[RUN_TRAILER]),
            undone=commit.sha in undone,
        )
        for commit in commits
        if RUN_TRAILER in commit.trailers
    ]


def _find_run(repo: GitRepo, commit: str) -> LibraryRun:
    """By its full commit, or the first 7 characters or more."""
    if len(commit) >= 7:
        for run in _list_runs(repo):
            if run.commit.startswith(commit):
                return run
    raise UnknownLibraryRunError(f"No library run {commit}")
