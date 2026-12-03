from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.waiting import wait_until


@pytest.fixture
def scanned(client, watched):
    """Writes files and waits until a scan saved them."""

    def scanned(files):
        for name, text in files.items():
            (watched / name).write_text(text, encoding="utf-8")
        client.post("/scans")
        wait_until(lambda: client.get("/artifacts").json()["total"] == len(files))

    return scanned


def test_plan_is_not_found_before_one_is_made(client):
    assert client.get("/library/plan").status_code == 404


def test_makes_a_plan_and_lists_its_files(client, watched, scanned):
    scanned({"report.py": "print('csv report')\n", "keys.py": "password = 'hunter2hunter2'\n"})

    created = client.post("/library/plan")

    assert created.status_code == 200
    assert created.json()["counts"] == {"copy": 1, "update": 0, "keep": 0, "skip": 1}
    page = client.get("/library/plan", params={"action": "copy"}).json()
    assert page["id"] == created.json()["id"]
    assert page["total"] == 1
    item = page["items"][0]
    assert Path(item["source"]) == watched / "report.py"
    assert item | {"artifact_id": None, "source": None} == {
        "artifact_id": None,
        "source": None,
        "action": "copy",
        "reason": None,
        "unit": "data-processing/report.py",
        "target": "data-processing/report.py",
        "topic": "data-processing",
        "topic_source": "hints",
    }


def test_pages_the_plan(client, scanned):
    scanned({name: f"print('{name}')\n" for name in ["a.py", "b.py", "c.py"]})
    client.post("/library/plan")

    page = client.get("/library/plan", params={"limit": 1, "offset": 1}).json()

    assert (page["total"], [Path(item["source"]).name for item in page["items"]]) == (3, ["b.py"])


def test_unreadable_manifest_is_a_conflict(client, tmp_path):
    manifest = tmp_path / "library" / ".kamaji" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("[]", encoding="utf-8")

    response = client.post("/library/plan")

    assert response.status_code == 409
    assert "manifest" in response.json()["detail"]


def test_runs_a_plan_then_undoes_it(client, scanned, tmp_path):
    scanned({"report.py": "print('csv report')\n"})
    plan_id = client.post("/library/plan").json()["id"]

    response = client.post("/library/runs", json={"plan_id": plan_id})

    assert response.status_code == 202
    wait_until(lambda: client.get("/library/runs").json()["status"]["state"] == "ready")
    runs = client.get("/library/runs").json()
    assert (runs["items"][0]["message"], runs["items"][0]["plan_id"]) == ("Copy 1 file", plan_id)
    assert (tmp_path / "library" / "data-processing" / "report.py").exists()

    undo = client.post(f"/library/runs/{runs['items'][0]['commit']}/undo")

    assert undo.status_code == 200
    assert client.get("/library/runs").json()["items"][0]["undone"] is True
    assert not (tmp_path / "library" / "data-processing" / "report.py").exists()


def test_running_an_old_plan_is_refused(client, scanned):
    scanned({"report.py": "print('csv report')\n"})
    old_id = client.post("/library/plan").json()["id"]
    client.post("/library/plan")

    assert client.post("/library/runs", json={"plan_id": old_id}).status_code == 404


def test_undoing_an_unknown_run_is_not_found(client):
    assert client.post("/library/runs/0000000/undo").status_code == 404


def test_library_inside_a_watched_folder_is_never_scanned(write_config, watched, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    (watched / "library" / "data-processing").mkdir(parents=True)
    (watched / "library" / "data-processing" / "report.py").write_text("print('copy')\n", encoding="utf-8")
    (watched / "report.py").write_text("print('original')\n", encoding="utf-8")

    with TestClient(create_app(write_config(library_path=(watched / "library").as_posix()))) as client:
        wait_until(lambda: client.get("/system/status").json()["last_scan"] is not None)

        assert [item["path"] for item in client.get("/artifacts").json()["items"]] == [str(watched / "report.py")]
