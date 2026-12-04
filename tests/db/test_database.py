from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.db.database import open_database
from app.db.rows import Base


def test_creates_missing_folder_and_file(tmp_path):
    path = tmp_path / ".code-kamaji" / "kamaji.sqlite3"

    open_database(path).dispose()

    assert path.exists()


def test_creates_tables(engine):
    assert inspect(engine).get_table_names() == ["alembic_version", "artifacts", "explanations", "scan_runs"]


def test_migrations_match_the_row_classes(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


def test_db_from_before_migrations_is_upgraded(tmp_path):
    path = tmp_path / "kamaji.sqlite3"
    engine = open_database(path)
    with engine.begin() as connection:  # back to the schema create_all made, with no version table
        connection.execute(text("DROP INDEX ix_artifacts_name"))
        connection.execute(text("DROP INDEX ix_artifacts_hash"))
        connection.execute(text("DROP INDEX ix_artifacts_status"))
        for column in ("language", "confidence", "reasons", "sensitive_reason", "name", "fingerprint", "file_id"):
            connection.execute(text(f"ALTER TABLE artifacts DROP COLUMN {column}"))
        connection.execute(text("DROP TABLE alembic_version"))
        connection.execute(text("DROP TABLE explanations"))
        connection.execute(
            text(
                "INSERT INTO artifacts VALUES ('1', '/home/ana', 'tools/Backup.py', 1, 'x', NULL, NULL, 'script', 1,"
                " 'active', 'x', 'x')"
            )
        )
    engine.dispose()

    engine = open_database(path)

    columns = [column["name"] for column in inspect(engine).get_columns("artifacts")]
    assert "sensitive_reason" in columns
    assert "fingerprint" in columns
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM artifacts")).scalar() == "backup.py"
    engine.dispose()


def test_uses_wal_mode(engine):
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_reopening_keeps_saved_data(tmp_path):
    path = tmp_path / "kamaji.sqlite3"
    engine = open_database(path)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE notes (text TEXT)"))
        connection.execute(text("INSERT INTO notes VALUES ('hi')"))
    engine.dispose()

    engine = open_database(path)

    with engine.connect() as connection:
        assert connection.execute(text("SELECT text FROM notes")).scalar() == "hi"
    engine.dispose()
