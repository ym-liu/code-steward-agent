from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from app.services.models.artifact import Artifact
from app.services.models.scan import FoundFile
from app.services.rules.identity import is_modified, match_moves

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
LATER = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


def make_artifact(**changes):
    artifact = Artifact(
        root=Path("/home/ana"),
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


# is_modified


def test_same_size_and_time_is_not_modified():
    assert not is_modified(make_artifact(), make_found())


def test_new_content_is_modified():
    assert is_modified(make_artifact(), make_found(modified_at=LATER, hash="cd34"))


def test_touch_with_same_content_is_not_modified():
    assert not is_modified(make_artifact(), make_found(modified_at=LATER))


def test_change_without_hash_counts_as_modified():
    assert is_modified(make_artifact(hash=None), make_found(size=999, hash=None))


# match_moves


def test_vanished_and_new_file_with_same_hash_is_a_move():
    artifact = make_artifact()
    found = make_found(relative_path=Path("tools") / "backup.py")

    assert match_moves([artifact], [found]) == [(artifact, found)]


def test_different_hash_is_not_a_move():
    assert match_moves([make_artifact()], [make_found(hash="cd34")]) == []


def test_files_without_hash_are_never_moves():
    assert match_moves([make_artifact(hash=None)], [make_found(hash=None)]) == []


def test_same_file_id_is_a_move_even_with_new_content():
    artifact = make_artifact(file_id="1:42")
    found = make_found(relative_path=Path("backup_v2.py"), hash="cd34", file_id="1:42")

    assert match_moves([artifact], [found]) == [(artifact, found)]


def test_same_file_id_is_a_move_without_hashes():
    artifact = make_artifact(hash=None, file_id="1:42")
    found = make_found(hash=None, file_id="1:42")

    assert match_moves([artifact], [found]) == [(artifact, found)]


def test_file_id_wins_over_hash():
    renamed = make_artifact(relative_path=Path("a.py"), file_id="1:42")
    copied = make_artifact(relative_path=Path("b.py"), file_id="1:7")
    found = make_found(relative_path=Path("c.py"), file_id="1:7")

    assert match_moves([renamed, copied], [found]) == [(copied, found)]


def test_each_vanished_artifact_moves_only_once():
    artifact = make_artifact()
    first = make_found(relative_path=Path("a.py"))
    second = make_found(relative_path=Path("b.py"))

    assert len(match_moves([artifact], [first, second])) == 1
