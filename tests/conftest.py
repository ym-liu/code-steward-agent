import pytest
from fastapi.testclient import TestClient

from app.core.config import Config
from app.db.database import open_database
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    watched = tmp_path / "watched"
    watched.mkdir()
    config = Config(watched_folders=[watched], database_path=tmp_path / "kamaji.sqlite3")
    with TestClient(create_app(config)) as client:
        yield client


@pytest.fixture
def engine(tmp_path):
    engine = open_database(tmp_path / "kamaji.sqlite3")
    yield engine
    engine.dispose()
