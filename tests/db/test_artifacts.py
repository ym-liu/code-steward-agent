from dataclasses import replace

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.artifacts import (
    get_artifact,
    list_artifacts,
    list_artifacts_in_root,
    list_artifacts_named,
    list_artifacts_with_hash,
    upsert_artifact,
)
from app.db.rows import ArtifactRow


def make_row(**changes):
    row = ArtifactRow(
        id="6f1c2a9e-0b7d-4c1e-9a3f-2d5e8b7c4a10",
        root="/home/ana",
        relative_path="tools/backup.py",
        name="backup.py",
        size=120,
        modified_at="2026-11-29T14:03:00+00:00",
        hash="ab12",
        file_id=None,
        fingerprint=None,
        error=None,
        kind="script",
        language="Python",
        confidence=0.8,
        reasons='["extension .py"]',
        sensitive_reason=None,
        classifier_version=1,
        status="active",
        status_changed_at="2026-11-29T14:03:00+00:00",
        first_seen="2026-11-29T14:03:00+00:00",
    )
    return replace(row, **changes)


def upsert(engine, *rows):
    """Commit in a separate session, so tests read what's really in the DB."""
    with Session(engine) as session, session.begin():
        for row in rows:
            upsert_artifact(session, row)


def test_get_returns_upserted_artifact(engine):
    row = make_row()
    upsert(engine, row)

    with Session(engine) as session:
        assert get_artifact(session, row.id) == row


def test_get_returns_none_for_unknown_id(engine):
    with Session(engine) as session:
        assert get_artifact(session, "not-saved") is None


def test_upserting_same_id_updates_it(engine):
    upsert(engine, make_row())
    updated = make_row(size=999, hash=None, error="permission denied")

    upsert(engine, updated)

    with Session(engine) as session:
        assert list_artifacts(session) == [updated]


def test_upserting_wrong_type_fails(engine):
    with pytest.raises(IntegrityError):
        upsert(engine, make_row(size="not a number"))


def test_list_is_sorted_by_location(engine):
    second = make_row(id="b", relative_path="tools/zip.sh")
    first = make_row(id="a", relative_path="tools/backup.py")
    upsert(engine, second, first)

    with Session(engine) as session:
        assert list_artifacts(session) == [first, second]


def test_list_is_empty_for_new_db(engine):
    with Session(engine) as session:
        assert list_artifacts(session) == []


def test_list_in_root_filters_by_root_and_status(engine):
    wanted = make_row(id="a")
    other_root = make_row(id="b", root="/home/bo")
    deleted = make_row(id="c", status="deleted")
    upsert(engine, wanted, other_root, deleted)

    with Session(engine) as session:
        assert list_artifacts_in_root(session, "/home/ana", ["active"]) == [wanted]


def test_list_with_hash_matches_hash_and_status(engine):
    same = make_row(id="1", relative_path="a.py")
    deleted = make_row(id="2", relative_path="b.py", status="deleted")
    other = make_row(id="3", relative_path="c.py", hash="cd34")
    upsert(engine, same, deleted, other)

    with Session(engine) as session:
        rows = list_artifacts_with_hash(session, "ab12", ["active"])

    assert [row.id for row in rows] == ["1"]


def test_list_named_matches_name_and_status(engine):
    same = make_row(id="1", relative_path="a/run.py", name="run.py")
    deleted = make_row(id="2", relative_path="b/run.py", name="run.py", status="deleted")
    other = make_row(id="3", relative_path="a/train.py", name="train.py")
    upsert(engine, same, deleted, other)

    with Session(engine) as session:
        rows = list_artifacts_named(session, "run.py", ["active"])

    assert [row.id for row in rows] == ["1"]
