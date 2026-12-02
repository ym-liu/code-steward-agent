def test_full_scan_is_queued(client):
    response = client.post("/scans")

    assert response.status_code == 202
    assert response.json() == {"paths": None}


def test_path_scan_is_queued(client, watched):
    response = client.post("/scans", json={"paths": [str(watched / "tools")]})

    assert response.status_code == 202
    assert response.json() == {"paths": [str(watched / "tools")]}


def test_out_of_scope_paths_are_named(client, watched, tmp_path):
    outside = tmp_path / "elsewhere"

    response = client.post("/scans", json={"paths": [str(watched / "ok"), str(outside)]})

    assert response.status_code == 422
    assert response.json()["detail"]["paths"] == [str(outside)]


def test_relative_path_is_rejected(client):
    assert client.post("/scans", json={"paths": ["scripts"]}).status_code == 422


def test_empty_paths_are_rejected(client):
    assert client.post("/scans", json={"paths": []}).status_code == 422


def test_scan_while_stopped_is_a_conflict(client):
    client.post("/system/stop")
    client.app.state.agent.join()

    assert client.post("/scans").status_code == 409
