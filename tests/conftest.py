import pytest
import yaml
from fastapi.testclient import TestClient

from app.db.database import open_database
from app.main import create_app


@pytest.fixture
def watched(tmp_path):
    folder = tmp_path / "watched"
    folder.mkdir()
    return folder


@pytest.fixture
def write_config(tmp_path, watched):
    """Writes config.yaml: the test defaults, changed by `settings`. Returns its path."""
    path = tmp_path / "config.yaml"

    def write(**settings):
        defaults = {
            "watched_folders": [watched.as_posix()],
            "database_path": (tmp_path / "kamaji.sqlite3").as_posix(),
            "log_path": (tmp_path / "kamaji.log").as_posix(),
            "library_path": (tmp_path / "library").as_posix(),
        }
        path.write_text(yaml.safe_dump(defaults | settings), encoding="utf-8")
        return path

    return write


@pytest.fixture
def client(write_config, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    with TestClient(create_app(write_config())) as client:
        yield client


@pytest.fixture
def engine(tmp_path):
    engine = open_database(tmp_path / "kamaji.sqlite3")
    yield engine
    engine.dispose()
