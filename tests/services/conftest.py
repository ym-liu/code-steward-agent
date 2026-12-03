import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.settings import BatchLimits, Settings, Topic
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.explanations import ExplanationRepository
from app.services.rules.families import fingerprint

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)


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
def library_settings(watched, library):
    """Settings for library tests: two topics, AI off."""
    return Settings(
        watched_folders=[watched],
        deny_paths=[library],
        library_path=library,
        ignore=[],
        max_file_size=10**6,
        full_scan_interval=timedelta(days=30),
        watcher_batch=BatchLimits(max_paths=1, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=1)),
        topics=[
            Topic(id="machine-learning", description="Models", hints=["torch"]),
            Topic(id="data-processing", description="Data", hints=["csv", "report"]),
        ],
    )


@pytest.fixture
def save(artifacts, watched):
    """Writes a file in the watched folder and saves it as scanned. Pass `id` to save a new version of one."""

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
