import pytest
from fastapi.testclient import TestClient

from app.core.config import Config
from app.db.database import open_database
from app.main import create_app


@pytest.fixture
def watched(tmp_path):
    folder = tmp_path / "watched"
    folder.mkdir()
    return folder


@pytest.fixture
def client(tmp_path, watched, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    config = Config(watched_folders=[watched], database_path=tmp_path / "kamaji.sqlite3")
    with TestClient(create_app(config)) as client:
        yield client


@pytest.fixture
def engine(tmp_path):
    engine = open_database(tmp_path / "kamaji.sqlite3")
    yield engine
    engine.dispose()
