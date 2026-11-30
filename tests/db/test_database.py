from sqlalchemy import inspect, text

from app.db.database import open_database


def test_creates_missing_folder_and_file(tmp_path):
    path = tmp_path / ".code-kamaji" / "kamaji.sqlite3"

    open_database(path).dispose()

    assert path.exists()


def test_creates_tables(engine):
    assert inspect(engine).get_table_names() == ["artifacts", "scan_runs"]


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
