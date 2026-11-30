from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.rows import ScanRunRow
from app.db.scan_runs import get_scan_run, list_scan_runs_with_status, upsert_scan_run
from app.services.models.scan import ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.times import format_time, parse_time


class ScanRunRepository:
    """Saves and loads `ScanRun`s. Keeps `ScanRunRow` out of the rest of services."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, scan_run: ScanRun) -> None:
        with Session(self._engine) as session, session.begin():
            upsert_scan_run(session, _to_row(scan_run))

    def get(self, scan_run_id: UUID) -> ScanRun | None:
        with Session(self._engine) as session:
            row = get_scan_run(session, str(scan_run_id))
            if row is None:
                return None
            return _to_scan_run(row)

    def list_with_status(self, status: ScanStatus) -> list[ScanRun]:
        with Session(self._engine) as session:
            return [_to_scan_run(row) for row in list_scan_runs_with_status(session, status.value)]


def _to_row(scan_run: ScanRun) -> ScanRunRow:
    return ScanRunRow(
        id=str(scan_run.id),
        trigger=scan_run.trigger.value,
        started_at=format_time(scan_run.started_at),
        finished_at=format_time(scan_run.finished_at) if scan_run.finished_at else None,
        status=scan_run.status.value,
        error=scan_run.error,
        created=scan_run.created,
        modified=scan_run.modified,
        moved=scan_run.moved,
        deleted=scan_run.deleted,
        skipped=scan_run.skipped,
    )


def _to_scan_run(row: ScanRunRow) -> ScanRun:
    return ScanRun(
        id=UUID(row.id),
        trigger=ScanTrigger(row.trigger),
        started_at=parse_time(row.started_at),
        finished_at=parse_time(row.finished_at) if row.finished_at else None,
        status=ScanStatus(row.status),
        error=row.error,
        created=row.created,
        modified=row.modified,
        moved=row.moved,
        deleted=row.deleted,
        skipped=row.skipped,
    )
