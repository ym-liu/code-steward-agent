from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, event, inspect

MIGRATIONS = Path(__file__).parent / "migrations"
FIRST_REVISION = "0001"  # the schema DBs had before migrations


def open_database(path: Path) -> Engine:
    """Open the SQLite file, creating it if needed, and bring its schema up to date."""
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    event.listen(engine, "connect", _enable_wal)
    with engine.begin() as connection:
        _migrate(connection)
    return engine


def _migrate(connection: Connection) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    tables = inspect(connection).get_table_names()
    if "artifacts" in tables and "alembic_version" not in tables:
        command.stamp(config, FIRST_REVISION)  # made before migrations, by create_all
    command.upgrade(config, "head")


def _enable_wal(connection, _record) -> None:
    connection.execute("PRAGMA journal_mode = WAL")  # the API can read while the loop writes
