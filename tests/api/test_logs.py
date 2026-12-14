from uuid import uuid4

from tests.waiting import wait_until


def messages(response):
    return [item["message"] for item in response.json()["items"]]


def test_agent_writes_to_the_log(client):
    wait_until(lambda: "Agent started" in messages(client.get("/logs")))


def test_level_filter(client):
    wait_until(lambda: messages(client.get("/logs")))

    assert client.get("/logs", params={"level": "ERROR"}).json() == {"items": []}


def test_since_needs_a_timezone(client):
    assert client.get("/logs", params={"since": "2026-12-02T14:00:00"}).status_code == 422


def test_invalid_config_is_logged_and_the_old_one_stays(client, write_config):
    write_config(max_file_size_mb=0)

    client.post("/config/reload")

    [message] = messages(client.get("/logs", params={"level": "WARNING", "search": "refused"}))
    assert message.startswith("Refused POST /config/reload: ")
    assert "max_file_size_mb" in message


def test_refused_requests_are_logged_with_the_reason(client, tmp_path):
    outside = tmp_path / "outside"
    client.post("/scans", json={"paths": [str(outside)]})
    client.post("/scans", json={"paths": "oops"})
    client.post("/library/runs", json={"plan_id": str(uuid4())})
    client.post("/system/start")

    start, run, malformed, scope = messages(client.get("/logs", params={"search": "refused"}))

    assert start.startswith("Refused POST /system/start: ")
    assert run == "Refused POST /library/runs: Not the latest plan: POST /library/plan for a new one"
    assert malformed.startswith("Refused POST /scans: ")
    assert scope.startswith("Refused POST /scans: ")
    assert "outside" in scope


def test_failed_reads_are_not_logged(client):
    assert client.get("/library/plan").status_code == 404

    assert messages(client.get("/logs", params={"search": "refused"})) == []


def test_long_reasons_are_cut(client, tmp_path):
    client.post("/scans", json={"paths": [str(tmp_path / f"outside-{number}") for number in range(1000)]})

    [message] = messages(client.get("/logs", params={"search": "refused"}))
    assert len(message) < 600
