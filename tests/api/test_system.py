from tests.waiting import wait_until


def test_health_returns_ok(client):
    response = client.get("/system/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_agent_runs_after_startup(client):
    response = client.get("/system/status")

    assert response.status_code == 200
    assert response.json()["state"] == "running"


def test_start_while_running_is_a_conflict(client):
    response = client.post("/system/start")

    assert response.status_code == 409


def test_stop_then_start_again(client):
    stopped = client.post("/system/stop")
    client.app.state.agent.join()
    started = client.post("/system/start")

    assert stopped.status_code == 200
    assert stopped.json()["state"] in {"stopping", "stopped"}
    assert started.status_code == 200
    assert started.json()["state"] == "running"


def test_stop_twice_is_a_conflict(client):
    client.post("/system/stop")

    assert client.post("/system/stop").status_code == 409


def test_status_shows_the_watched_folder(client, watched):
    wait_until(lambda: client.get("/system/status").json()["watched_folders"])

    assert client.get("/system/status").json()["watched_folders"] == [str(watched)]


def test_status_shows_ai_off_by_default(client):
    wait_until(lambda: client.get("/system/status").json()["ai"]["state"] == "off")

    assert client.get("/system/status").json()["ai"]["waiting"] == 0


def test_status_shows_resource_use(client):
    resources = client.get("/system/status").json()["resources"]

    assert resources["memory_mb"] > 0
    assert resources["db_size_mb"] > 0
