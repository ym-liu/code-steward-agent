import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.integrations.ai.ollama import Generated, OllamaError
from app.services.explainer import Explainer
from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.explanation import ExplainerState, ExplanationState
from app.services.models.settings import AISettings, BatchLimits, Settings, Topic
from tests.waiting import wait_until

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
MODEL = "qwen3.5:4b-q4_K_M"
AI = AISettings(url="http://127.0.0.1:11434", model=MODEL, max_cpu_percent=50, pause_on_battery=True)
TOPICS = [Topic(id="data-processing", description="Reading data", hints=[])]
ANSWER = {
    "summary": "Prints a greeting",
    "usage": "python hello.py",
    "inputs": [],
    "outputs": ["a greeting"],
    "topic": "data-processing",
    "evidence": [{"line": 1, "claim": "prints"}],
}


class FakeModel:
    def __init__(self, answer=None, *, pulled=True, reachable=True, slow=False):
        self.answer = answer or ANSWER
        self.pulled = pulled
        self.reachable = reachable
        self.slow = slow  # keep asking should_stop until it says stop
        self.prompts = []
        self.options = []

    def list_models(self):
        if not self.reachable:
            raise OllamaError("Can't reach Ollama")
        return {MODEL: 1000} if self.pulled else {}

    def list_loaded(self):
        return []

    def generate(self, *, model, prompt, schema, options, keep_alive, should_stop):
        self.prompts.append(prompt)
        self.options.append(options)
        while self.slow:
            if should_stop():
                return None
        return Generated(text=json.dumps(self.answer), prompt_tokens=10, output_tokens=10, seconds=1.5)


class FakeMonitor:
    def __init__(self):
        self.cpu = 10.0
        self.cpu_without_ollama = 10.0
        self.memory = 10**12
        self.battery = False

    def cpu_percent(self, *, excluding=None):
        return self.cpu if excluding is None else self.cpu_without_ollama

    def cpu_count(self):
        return 8

    def available_memory(self):
        return self.memory

    def on_battery(self):
        return self.battery


@pytest.fixture(autouse=True)
def fast_checks(monkeypatch):
    monkeypatch.setattr("app.services.explainer.IDLE_SECONDS", 0.03)
    monkeypatch.setattr("app.services.explainer.CHECK_SECONDS", 0.01)
    monkeypatch.setattr("app.services.explainer.BUSY_SECONDS", 0.03)


@pytest.fixture
def make_explainer(explanations):
    explainers = []

    def make(model, monitor=None, ai=AI):
        settings = Settings(
            watched_folders=[],
            deny_paths=[],
            library_path=Path("library"),
            ignore=[],
            max_file_size=10**6,
            full_scan_interval=timedelta(days=30),
            watcher_batch=BatchLimits(max_paths=1, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=1)),
            topics=TOPICS,
            ai=ai,
        )
        explainer = Explainer(
            explanations=explanations,
            connect=lambda _url: model,
            monitor=monitor or FakeMonitor(),
            settings=settings,
        )
        explainers.append(explainer)
        return explainer

    yield make
    for explainer in explainers:
        explainer.stop()
        explainer.join()


def save_file(artifacts, folder: Path, name, text, kind=ArtifactKind.SCRIPT, **changes):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    artifact = Artifact(
        root=folder,
        relative_path=Path(name),
        size=path.stat().st_size,
        modified_at=changes.pop("modified_at", NOW),
        hash=hashlib.sha256(path.read_bytes()).hexdigest(),
        kind=kind,
        status_changed_at=NOW,
        first_seen=NOW,
        **changes,
    )
    artifacts.save(artifact)
    return artifact


def state_of(explainer):
    return explainer.status().state


def test_explains_a_script_and_saves_it(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    found = explainer.find_explanation(artifact)
    assert found.state == ExplanationState.READY
    assert found.explanation.answer.summary == "Prints a greeting"
    assert "1| print('hi')" in model.prompts[0]
    assert model.options[0]["num_thread"] == 4  # half the cores


def test_copies_are_explained_once(make_explainer, artifacts, tmp_path):
    (tmp_path / "copy").mkdir()
    save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    save_file(artifacts, tmp_path / "copy", "hello.py", "print('hi')\n")
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert len(model.prompts) == 1


def test_secrets_never_reach_the_model(make_explainer, artifacts, tmp_path):
    padding = "print('hi')\n" * 800  # past the first 8 KB, so classification didn't see it
    save_file(artifacts, tmp_path, "deploy.py", padding + "TOKEN = 'ghp_" + "a" * 36 + "'\n")
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert "ghp_" not in model.prompts[0]


def test_sensitive_files_and_other_kinds_are_skipped(make_explainer, artifacts, tmp_path):
    secret = save_file(artifacts, tmp_path, "keys.py", "print(1)\n", sensitive_reason="secret file name")
    data = save_file(artifacts, tmp_path, "data.csv", "a,b\n", kind=ArtifactKind.DATA)
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert model.prompts == []
    assert explainer.find_explanation(secret).state == ExplanationState.SKIPPED
    assert explainer.find_explanation(data).reason == "only scripts, wrappers and notebooks are explained, this is data"


def test_notebook_shows_the_model_only_its_code(make_explainer, artifacts, tmp_path):
    cells = [{"cell_type": "code", "source": ["df.plot()"], "outputs": [{"data": {"image/png": "iVBORw0KG"}}]}]
    save_file(artifacts, tmp_path, "eda.ipynb", json.dumps({"cells": cells}), kind=ArtifactKind.NOTEBOOK)
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert "1| df.plot()" in model.prompts[0]
    assert "iVBORw0KG" not in model.prompts[0]


def test_broken_notebook_is_skipped(make_explainer, artifacts, tmp_path):
    save_file(artifacts, tmp_path, "eda.ipynb", '{"cells": [', kind=ArtifactKind.NOTEBOOK)
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert model.prompts == []


def test_invalid_answer_is_saved_as_failed(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    explainer = make_explainer(FakeModel(ANSWER | {"evidence": [{"line": 40, "claim": "made up"}]}))

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    found = explainer.find_explanation(artifact)
    assert found.state == ExplanationState.FAILED
    assert found.reason == "evidence line 40 isn't in the file"


def test_failed_explanation_is_explained_again_on_request(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    model = FakeModel(ANSWER | {"evidence": [{"line": 40, "claim": "made up"}]})
    explainer = make_explainer(model)
    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)
    model.answer = ANSWER

    assert explainer.explain_again(artifact).state == ExplanationState.WAITING
    wait_until(lambda: explainer.find_explanation(artifact).state == ExplanationState.READY)
    assert len(model.prompts) == 2


def test_file_changed_since_the_scan_waits_for_the_next_scan(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    (tmp_path / "hello.py").write_text("print('changed')\n", encoding="utf-8")
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert model.prompts == []
    assert explainer.find_explanation(artifact).state == ExplanationState.WAITING


def test_waits_while_the_cpu_is_busy(make_explainer, artifacts, tmp_path):
    save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    monitor = FakeMonitor()
    monitor.cpu = 90
    model = FakeModel()
    explainer = make_explainer(model, monitor)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.WAITING_FOR_IDLE)
    assert explainer.status().reason == "CPU at 90%, waiting for under 50%"
    assert model.prompts == []

    monitor.cpu = 10
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)
    assert len(model.prompts) == 1


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"battery": True}, "on battery"),
        ({"memory": 1000}, "not enough free memory to load the model"),
    ],
)
def test_waits_on_battery_or_low_memory(make_explainer, artifacts, tmp_path, change, reason):
    save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    monitor = FakeMonitor()
    for name, value in change.items():
        setattr(monitor, name, value)
    explainer = make_explainer(FakeModel(), monitor)

    explainer.start()

    wait_until(lambda: explainer.status().reason == reason)


def test_answer_stops_when_other_programs_need_the_cpu(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    monitor = FakeMonitor()
    model = FakeModel(slow=True)
    explainer = make_explainer(model, monitor)
    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.EXPLAINING)

    monitor.cpu_without_ollama = 95
    monitor.cpu = 95  # so it waits instead of starting again

    wait_until(lambda: state_of(explainer) == ExplainerState.WAITING_FOR_IDLE)
    assert explainer.find_explanation(artifact).state == ExplanationState.WAITING  # nothing saved


def test_newest_file_goes_first(make_explainer, artifacts, tmp_path):
    save_file(artifacts, tmp_path, "old.py", "print('old')\n", modified_at=NOW - timedelta(days=1))
    save_file(artifacts, tmp_path, "new.py", "print('new')\n")
    model = FakeModel()
    explainer = make_explainer(model)

    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    assert "new.py" in model.prompts[0]


@pytest.mark.parametrize(
    ("model", "reason"),
    [
        (FakeModel(pulled=False), f"model not pulled: run `ollama pull {MODEL}`"),
        (FakeModel(reachable=False), "Can't reach Ollama. Is Ollama running?"),
    ],
)
def test_not_ready_without_ollama_or_the_model(make_explainer, model, reason):
    explainer = make_explainer(model)

    explainer.start()

    wait_until(lambda: state_of(explainer) == ExplainerState.NOT_READY)
    assert explainer.status().reason == reason


def test_ai_off_explains_nothing(make_explainer, artifacts, tmp_path):
    artifact = save_file(artifacts, tmp_path, "hello.py", "print('hi')\n")
    explainer = make_explainer(FakeModel(), ai=None)

    explainer.start()

    wait_until(lambda: state_of(explainer) == ExplainerState.OFF)
    assert explainer.find_explanation(artifact).reason == "AI is off in the config"


def test_stops(make_explainer):
    explainer = make_explainer(FakeModel())
    explainer.start()
    wait_until(lambda: state_of(explainer) == ExplainerState.DONE)

    explainer.stop()
    explainer.join()

    assert state_of(explainer) == ExplainerState.STOPPED
