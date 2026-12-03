from datetime import timedelta

import pytest

from app.services.families import FamilyFinder
from app.services.models.artifact import ArtifactStatus
from app.services.models.family import FamilyRelation
from app.services.repositories.artifacts import ArtifactRepository
from tests.services.rules.test_families import NOW, SCRIPT, edited, make_artifact


@pytest.fixture
def repository(engine):
    return ArtifactRepository(engine)


@pytest.fixture
def finder(repository):
    return FamilyFinder(repository)


def paths(family):
    return [member.artifact.relative_path.as_posix() for member in family.members]


def test_alone_without_copies(repository, finder):
    artifact = make_artifact("a/run.py")
    repository.save_all([artifact, make_artifact("a/other.py", b"print('hi')")])

    assert paths(finder.find(artifact)) == ["a/run.py"]


def test_finds_duplicates_and_variants(repository, finder):
    artifact = make_artifact("a/run.py", modified_at=NOW - timedelta(days=1))
    duplicate = make_artifact("b/backup.py", modified_at=NOW - timedelta(days=2))
    variant = make_artifact("c/run.py", edited(SCRIPT, 3))
    repository.save_all([artifact, duplicate, variant])

    family = finder.find(artifact)

    assert paths(family) == ["c/run.py", "a/run.py", "b/backup.py"]
    assert family.members[0].relation == FamilyRelation.MAINLINE


def test_finds_members_linked_through_another_member(repository, finder):
    artifact = make_artifact("a/run.py")
    renamed_copy = make_artifact("b/backup.py", modified_at=NOW - timedelta(days=1))
    variant_of_copy = make_artifact("c/backup.py", edited(SCRIPT, 3), modified_at=NOW - timedelta(days=2))
    repository.save_all([artifact, renamed_copy, variant_of_copy])

    assert paths(finder.find(artifact)) == ["a/run.py", "b/backup.py", "c/backup.py"]


def test_inactive_artifacts_are_left_out(repository, finder):
    artifact = make_artifact("a/run.py")
    deleted = make_artifact("b/run.py", status=ArtifactStatus.DELETED)
    repository.save_all([artifact, deleted])

    assert paths(finder.find(artifact)) == ["a/run.py"]
    assert paths(finder.find(deleted)) == ["b/run.py"]


def test_family_size_is_capped(repository, finder, monkeypatch):
    monkeypatch.setattr("app.services.families.MAX_FAMILY_SIZE", 3)
    copies = [make_artifact(f"{number}/run.py") for number in range(5)]
    repository.save_all(copies)

    assert len(finder.find(copies[0]).members) == 3
