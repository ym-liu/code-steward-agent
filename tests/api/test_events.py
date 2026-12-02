from fastapi.testclient import TestClient

from app.main import create_app
from tests.waiting import wait_until


def test_events_are_off_by_default(client, watched):
    assert client.post("/events", json={"paths": [str(watched / "a.py")]}).status_code == 404


def test_fake_event_runs_a_batch(write_config, watched, tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    config = write_config(allow_fake_events=True, watcher_batch={"quiet_seconds": 0.05})
    with TestClient(create_app(config)) as client:
        wait_until(lambda: client.get("/system/status").json()["last_scan"] is not None)
        path = watched / "backup.py"
        path.write_text("print('hi')", encoding="utf-8")
        outside = tmp_path / "elsewhere.py"

        response = client.post("/events", json={"paths": [str(path), str(outside)]})

        assert response.status_code == 202
        assert response.json() == {"accepted": [str(path)], "ignored": [str(outside)]}
        wait_until(lambda: client.get("/artifacts").json()["total"] == 1)
