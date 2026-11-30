from dataclasses import replace

from sqlalchemy.orm import Session

from app.db.rows import ScanRunRow
from app.db.scan_runs import get_scan_run, list_scan_runs_with_status, upsert_scan_run


def make_row():
    return ScanRunRow(
        id="0b3e7c1a-5d2f-4a8e-9c6b-1f4d7e2a9b30",
        trigger="manual",
        started_at="2026-11-29T14:03:00+00:00",
        finished_at=None,
        status="running",
        error=None,
        created=0,
        modified=0,
        moved=0,
        deleted=0,
        skipped=0,
    )


def test_get_returns_upserted_scan_run(engine):
    row = make_row()
    with Session(engine) as session, session.begin():
        upsert_scan_run(session, row)

    with Session(engine) as session:
        assert get_scan_run(session, row.id) == row


def test_get_returns_none_for_unknown_id(engine):
    with Session(engine) as session:
        assert get_scan_run(session, "not-saved") is None


def test_list_with_status_skips_other_statuses(engine):
    running = make_row()
    done = replace(make_row(), id="done", status="completed")
    with Session(engine) as session, session.begin():
        upsert_scan_run(session, running)
        upsert_scan_run(session, done)

    with Session(engine) as session:
        assert list_scan_runs_with_status(session, "running") == [running]
