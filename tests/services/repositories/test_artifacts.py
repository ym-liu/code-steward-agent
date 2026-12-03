from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.models.artifact import Artifact, ArtifactFilters, ArtifactKind, ArtifactStatus
from app.services.repositories.artifacts import ArtifactRepository

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
HOME = Path("/home/ana")


def make_artifact(**changes):
    artifact = Artifact(
        root=HOME,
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


def test_list_under_returns_the_path_and_whats_inside(repository):
    file = make_artifact(relative_path=Path("deploy.sh"))
    inside = make_artifact(relative_path=Path("tools") / "deep" / "backup.py")
    same_prefix = make_artifact(relative_path=Path("tools2") / "backup.py")
    repository.save_all([file, inside, same_prefix])

    found = repository.list_under(HOME, [HOME / "deploy.sh", HOME / "tools"], [ArtifactStatus.ACTIVE])

    assert {artifact.id for artifact in found} == {file.id, inside.id}


def test_list_under_root_returns_the_whole_root(repository):
    artifacts = [make_artifact(relative_path=Path("a.py")), make_artifact(relative_path=Path("b") / "c.py")]
    repository.save_all(artifacts)

    assert repository.list_under(HOME, [HOME], [ArtifactStatus.ACTIVE]) == artifacts


def test_classification_comes_back_the_same(repository):
    artifact = make_artifact(language="Python", confidence=0.8, reasons=["extension .py"], sensitive_reason="x")

    repository.save(artifact)

    assert repository.get(artifact.id) == artifact


def test_list_page_filters(repository):
    script = make_artifact(relative_path=Path("Tools") / "train.py", kind=ArtifactKind.SCRIPT, language="Python")
    secret = make_artifact(relative_path=Path(".env"), kind=ArtifactKind.CONFIG, sensitive_reason="secret file name")
    deleted = make_artifact(relative_path=Path("old.py"), language="Python", status=ArtifactStatus.DELETED)
    repository.save_all([script, secret, deleted])

    def ids(**filters):
        items, total = repository.list_page(ArtifactFilters(**filters), limit=10, offset=0)
        assert total == len(items)
        return {artifact.id for artifact in items}

    assert ids(language="python") == {script.id}
    assert ids(sensitive=True) == {secret.id}
    assert ids(sensitive=False) == {script.id}
    assert ids(path_contains="tools") == {script.id}
    assert ids(kind=ArtifactKind.CONFIG) == {secret.id}
    assert ids(statuses=[ArtifactStatus.DELETED]) == {deleted.id}
