from pathlib import Path

from sqlalchemy import Engine, create_engine, event

from app.db.rows import Base


def open_database(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    event.listen(engine, "connect", _enable_wal)
    Base.metadata.create_all(engine)  # only creates missing tables, never changes existing ones
    return engine


def _enable_wal(connection, _record) -> None:
    connection.execute("PRAGMA journal_mode = WAL")  # the API can read while the loop writes
