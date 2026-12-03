import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.integrations.library import MANIFEST_PATH
from app.services.errors import InvalidLibraryError
from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.explanation import Answer, Evidence, Explanation
from app.services.models.library import PlanAction, TopicSource
from app.services.models.settings import AISettings, BatchLimits, Settings, Topic
from app.services.planner import Planner
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.explanations import ExplanationRepository
from app.services.rules.explanations import find_prompt_version
from app.services.rules.families import fingerprint

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
MODEL = "qwen3.5:4b-q4_K_M"
TOPICS = [
    Topic(id="machine-learning", description="Models", hints=["torch"]),
    Topic(id="data-processing", description="Data", hints=["csv", "report"]),
]
REPORT = "\n".join(["from helpers import total", "", *(f"step_{number} = total('{number}')" for number in range(20))])


@pytest.fixture
def artifacts(engine):
    return ArtifactRepository(engine)


@pytest.fixture
def explanations(engine):
    return ExplanationRepository(engine)


@pytest.fixture
def library(tmp_path):
    return tmp_path / "library"


@pytest.fixture
def make_planner(artifacts, explanations, watched, library):
    def make(ai=None):
        settings = Settings(
            watched_folders=[watched],
            deny_paths=[library],
            library_path=library,
            ignore=[],
            max_file_size=10**6,
            full_scan_interval=timedelta(days=30),
            watcher_batch=BatchLimits(max_paths=1, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=1)),
            topics=TOPICS,
            ai=ai,
        )
        return Planner(artifacts, explanations, settings)

    return make


@pytest.fixture
def save(artifacts, watched):
    def save(name, text, kind=ArtifactKind.SCRIPT, language="Python", **changes):
        path = watched / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        data = path.read_bytes()
        artifact = Artifact(
            root=watched,
            relative_path=Path(name),
            size=len(data),
            modified_at=changes.pop("modified_at", NOW),
            hash=hashlib.sha256(data).hexdigest(),
            fingerprint=fingerprint(data),
            kind=kind,
            language=language,
            status_changed_at=NOW,
            first_seen=NOW,
            **changes,
        )
        artifacts.save(artifact)
        return artifact

    return save


def by_path(plan, watched):
    return {file.source.relative_to(watched).as_posix(): file for file in plan.files}


def write_manifest(library, files):
    (library / MANIFEST_PATH).parent.mkdir(parents=True, exist_ok=True)
    (library / MANIFEST_PATH).write_text(json.dumps({"files": files}), encoding="utf-8")


def manifest_entry(artifact, file_hash):
    return {"artifact_id": str(artifact.id), "source": str(artifact.root / artifact.relative_path), "hash": file_hash}


def test_plans_a_wrapper_with_what_it_runs(make_planner, save, watched):
    save("run_report.bat", "python reports\\report.py data\\sales.csv\n", ArtifactKind.WRAPPER, "Batch")
    save("reports/report.py", REPORT, modified_at=NOW + timedelta(days=1))
    save("reports/helpers.py", "def total(rows):\n    return sum(rows)\n", ArtifactKind.SOURCE)
    save("archive/report.py", REPORT.replace("step_3", "old_3"))
    planner = make_planner()

    plan = planner.build()

    planned = by_path(plan, watched)
    assert {path: file.target and file.target.as_posix() for path, file in planned.items()} == {
        "run_report.bat": "data-processing/run_report/run_report.bat",
        "reports/helpers.py": "data-processing/run_report/reports/helpers.py",
        "reports/report.py": "data-processing/run_report/reports/report.py",
        "archive/report.py": None,
    }
    assert planned["run_report.bat"].topic_source == TopicSource.HINTS
    assert planned["archive/report.py"].reason == f"older version of {watched / 'reports/report.py'}"
    assert plan.counts == {PlanAction.COPY: 3, PlanAction.UPDATE: 0, PlanAction.KEEP: 0, PlanAction.SKIP: 1}
    assert planner.latest() is plan


def test_ai_topics_win_when_ai_is_on(make_planner, save, explanations, watched):
    report = save("report.py", REPORT)
    answer = Answer(
        summary="Trains",
        usage="",
        inputs=[],
        outputs=[],
        topic="machine-learning",
        evidence=[Evidence(line=1, claim="x")],
    )
    explanations.save(
        Explanation(
            hash=report.hash,
            model=MODEL,
            prompt_version=find_prompt_version(TOPICS),
            answer=answer,
            error=None,
            seconds=1,
            created_at=NOW,
        )
    )
    ai = AISettings(url="http://127.0.0.1:11434", model=MODEL, max_cpu_percent=50, pause_on_battery=True)

    planned = by_path(make_planner(ai).build(), watched)["report.py"]

    assert (planned.topic, planned.topic_source) == ("machine-learning", TopicSource.AI)


def test_library_copy_is_updated_only_if_you_left_it_alone(make_planner, save, watched, library):
    tool = save("tool.py", "print('new')\n")
    copy = library / "exercises" / "tool.py"
    copy.parent.mkdir(parents=True)
    copy.write_text("print('old')\n", encoding="utf-8")
    write_manifest(library, {"exercises/tool.py": manifest_entry(tool, hashlib.sha256(copy.read_bytes()).hexdigest())})

    planned = by_path(make_planner().build(), watched)["tool.py"]
    assert (planned.action, planned.target.as_posix()) == (PlanAction.UPDATE, "exercises/tool.py")

    copy.write_text("print('mine')\n", encoding="utf-8")
    planned = by_path(make_planner().build(), watched)["tool.py"]
    assert (planned.action, planned.reason) == (PlanAction.SKIP, "you edited the library copy")


def test_unreadable_manifest_is_an_error(make_planner, library):
    (library / MANIFEST_PATH).parent.mkdir(parents=True)
    (library / MANIFEST_PATH).write_text("{not json", encoding="utf-8")

    with pytest.raises(InvalidLibraryError, match="manifest"):
        make_planner().build()
