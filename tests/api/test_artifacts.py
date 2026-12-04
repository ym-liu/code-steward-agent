from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus
from tests.waiting import wait_until

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
ROOT = Path("/home/ana")


def make_artifact(name, kind, status=ArtifactStatus.ACTIVE):
    return Artifact(
        root=ROOT,
        relative_path=Path(name),
        size=1,
        modified_at=NOW,
        kind=kind,
        status=status,
        status_changed_at=NOW,
        first_seen=NOW,
    )


@pytest.fixture
def saved(client):
    artifacts = [
        make_artifact("a.py", ArtifactKind.SCRIPT),
        make_artifact("b.md", ArtifactKind.DOCUMENTATION),
        make_artifact("c.py", ArtifactKind.SCRIPT, ArtifactStatus.DELETED),
    ]
    client.app.state.artifact_repository.save_all(artifacts)
    return artifacts


def names(response):
    return [Path(item["path"]).name for item in response.json()["items"]]


def test_lists_artifacts_but_not_deleted_ones(client, saved):
    response = client.get("/artifacts")

    assert response.status_code == 200
    assert names(response) == ["a.py", "b.md"]
    assert response.json()["total"] == 2


def test_response_has_the_full_path(client, saved):
    item = client.get("/artifacts").json()["items"][0]

    assert Path(item["path"]) == ROOT / "a.py"
    assert item["id"] == str(saved[0].id)


def test_filters_by_status(client, saved):
    assert names(client.get("/artifacts", params={"status": "deleted"})) == ["c.py"]


def test_filters_by_kind(client, saved):
    assert names(client.get("/artifacts", params={"kind": "documentation"})) == ["b.md"]


def test_pages_with_limit_and_offset(client, saved):
    response = client.get("/artifacts", params={"limit": 1, "offset": 1})

    assert names(response) == ["b.md"]
    assert response.json()["total"] == 2


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 1001}, {"offset": -1}, {"kind": "nope"}])
def test_bad_query_is_rejected(client, params):
    assert client.get("/artifacts", params=params).status_code == 422


def test_new_file_shows_up_through_the_watcher(write_config, watched, monkeypatch):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    config = write_config(watcher_batch={"quiet_seconds": 0.05})
    with TestClient(create_app(config)) as client:
        wait_until(lambda: client.get("/system/status").json()["last_scan"] is not None)

        (watched / "backup.py").write_text("print('hi')", encoding="utf-8")

        wait_until(lambda: names(client.get("/artifacts")) == ["backup.py"])
        assert client.get("/system/status").json()["last_scan"]["trigger"] == "startup"  # no other scan ran


def test_get_one_artifact(client, saved):
    response = client.get(f"/artifacts/{saved[0].id}")

    assert response.status_code == 200
    assert response.json()["kind"] == "script"
    assert response.json()["sensitive"] is False


def test_one_artifact_has_its_family(client, saved):
    copy = replace(saved[0], id=uuid4(), relative_path=Path("copy") / "a.py", hash="ab12")
    original = replace(saved[0], hash="ab12")
    client.app.state.artifact_repository.save_all([original, copy])

    family = client.get(f"/artifacts/{saved[0].id}").json()["family"]

    assert [member["relation"] for member in family] == ["mainline", "duplicate"]
    assert {member["id"] for member in family} == {str(original.id), str(copy.id)}


def test_unknown_artifact_is_not_found(client):
    assert client.get("/artifacts/6f1c2a9e-0b7d-4c1e-9a3f-2d5e8b7c4a10").status_code == 404


def test_filter_by_path(client, saved):
    assert names(client.get("/artifacts", params={"path_contains": "B.MD"})) == ["b.md"]


def test_explanation_says_why_it_is_skipped(client, saved):
    response = client.get(f"/artifacts/{saved[0].id}/explanation")

    assert response.status_code == 200
    assert response.json() | {"model": None} == {
        "state": "skipped",
        "reason": "AI is off in the config",
        "model": None,
        "created_at": None,
        "answer": None,
    }


def test_skipped_file_is_not_explained_again(client, saved):
    response = client.post(f"/artifacts/{saved[0].id}/explanation")

    assert response.status_code == 409
    assert response.json()["detail"] == "AI is off in the config"


def test_explanation_of_unknown_artifact_is_not_found(client):
    assert client.get("/artifacts/6f1c2a9e-0b7d-4c1e-9a3f-2d5e8b7c4a10/explanation").status_code == 404
