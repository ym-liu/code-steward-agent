from dataclasses import replace

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.artifacts import get_artifact, list_artifacts, list_artifacts_in_root, upsert_artifact
from app.db.rows import ArtifactRow


def make_row(**changes):
    row = ArtifactRow(
        id="6f1c2a9e-0b7d-4c1e-9a3f-2d5e8b7c4a10",
        root="/home/ana",
        relative_path="tools/backup.py",
        size=120,
        modified_at="2026-11-29T14:03:00+00:00",
        hash="ab12",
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
