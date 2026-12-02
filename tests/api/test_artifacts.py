from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus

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
