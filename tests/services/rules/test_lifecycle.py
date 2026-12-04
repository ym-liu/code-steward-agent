from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from app.services.models.artifact import Artifact, ArtifactStatus
from app.services.models.scan import FoundFile
from app.services.rules.lifecycle import apply_found, move, new_artifact, set_status

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
LATER = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
ROOT = Path("/home/ana")


def make_artifact(**changes):
    artifact = Artifact(
        root=ROOT,
        relative_path=Path("backup.py"),
        size=120,
        modified_at=NOW,
        hash="ab12",
        status_changed_at=NOW,
        first_seen=NOW,
    )
    return replace(artifact, **changes)


def make_found(**changes):
    found = FoundFile(relative_path=Path("backup.py"), size=120, modified_at=NOW, hash="ab12")
    return replace(found, **changes)


# new_artifact


def test_new_artifact_is_active_and_copies_the_file():
    artifact = new_artifact(ROOT, make_found())

    assert artifact.status == ArtifactStatus.ACTIVE
    assert (artifact.root, artifact.relative_path, artifact.hash) == (ROOT, Path("backup.py"), "ab12")
    assert artifact.first_seen == artifact.status_changed_at


# apply_found


def test_nothing_changed():
    assert not apply_found(make_artifact(), make_found())


def test_new_content_is_applied():
    artifact = make_artifact()

    assert apply_found(artifact, make_found(size=300, modified_at=LATER, hash="cd34"))
    assert (artifact.size, artifact.modified_at, artifact.hash) == (300, LATER, "cd34")


def test_hash_is_filled_in_for_an_unchanged_file():
    artifact = make_artifact(hash=None)

    assert apply_found(artifact, make_found())
    assert artifact.hash == "ab12"


def test_found_again_becomes_active():
    artifact = make_artifact(status=ArtifactStatus.MISSING)

    assert apply_found(artifact, make_found())
    assert artifact.status == ArtifactStatus.ACTIVE
    assert artifact.status_changed_at > NOW


def test_read_again_clears_the_error():
    artifact = make_artifact(error="permission denied")

    assert apply_found(artifact, make_found())
    assert artifact.error is None


# move


def test_move_keeps_the_id_and_changes_the_path():
    artifact = make_artifact(status=ArtifactStatus.DELETED, error="gone")
    original_id = artifact.id

    move(artifact, make_found(relative_path=Path("old/backup.py"), hash="cd34", file_id="1:42"))

    assert artifact.id == original_id
    assert (artifact.relative_path, artifact.hash, artifact.file_id) == (Path("old/backup.py"), "cd34", "1:42")
    assert artifact.status == ArtifactStatus.ACTIVE
    assert artifact.error is None


# set_status


def test_set_status_records_when():
    artifact = make_artifact()

    set_status(artifact, ArtifactStatus.UNTRACKED)

    assert artifact.status == ArtifactStatus.UNTRACKED
    assert artifact.status_changed_at > NOW
