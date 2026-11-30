from sqlalchemy.orm import Session

from app.db.rows import ScanRunRow


def upsert_scan_run(session: Session, row: ScanRunRow) -> None:
    """Insert the row, or update it if its ID exists."""
    session.merge(row)


def get_scan_run(session: Session, scan_run_id: str) -> ScanRunRow | None:
    return session.get(ScanRunRow, scan_run_id)
