from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus
from app.services.repositories.artifacts import ArtifactRepository

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)


def make_artifact(**changes):
    artifact = Artifact(
        root=Path("/home/ana"),
        relative_path=Path("tools") / "backup.py",
        size=120,
        modified_at=NOW,
        status_changed_at=NOW,
        first_seen=NOW,
    )
    return replace(artifact, **changes)


@pytest.fixture
def repository(engine):
    return ArtifactRepository(engine)


def test_saved_artifact_comes_back_the_same(repository):
    artifact = make_artifact(
        hash="ab12",
        error="permission denied",
        kind=ArtifactKind.SCRIPT,
        classifier_version=1,
        status=ArtifactStatus.MISSING,
    )

    repository.save(artifact)

    assert repository.get(artifact.id) == artifact


def test_new_artifacts_get_different_ids():
    assert make_artifact().id != make_artifact().id


def test_get_returns_none_for_unknown_id(repository):
    assert repository.get(uuid4()) is None


def test_times_are_saved_in_utc(repository):
    montreal = timezone(timedelta(hours=-5))
    artifact = make_artifact(modified_at=datetime(2026, 11, 29, 9, 3, tzinfo=montreal))

    repository.save(artifact)

    saved = repository.get(artifact.id)
    assert saved.modified_at == NOW
    assert saved.modified_at.tzinfo == UTC


def test_rejects_time_without_timezone(repository):
    artifact = make_artifact(modified_at=datetime(2026, 11, 29, 14, 3))  # noqa: DTZ001

    with pytest.raises(ValueError, match="timezone"):
        repository.save(artifact)


def test_list_all_returns_saved_artifacts(repository):
    first = make_artifact(relative_path=Path("a.py"))
    second = make_artifact(relative_path=Path("b.py"))
    repository.save(second)
    repository.save(first)

    assert repository.list_all() == [first, second]


def test_list_in_root_skips_other_roots_and_statuses(repository):
    wanted = make_artifact()
    other_root = make_artifact(root=Path("/home/bo"))
    deleted = make_artifact(relative_path=Path("old.py"), status=ArtifactStatus.DELETED)
    repository.save_all([wanted, other_root, deleted])

    assert repository.list_in_root(Path("/home/ana"), [ArtifactStatus.ACTIVE]) == [wanted]
