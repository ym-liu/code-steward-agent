import time


def wait_until(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def messages(response):
    return [item["message"] for item in response.json()["items"]]


def test_agent_writes_to_the_log(client):
    wait_until(lambda: "Agent started" in messages(client.get("/logs")))


def test_level_filter(client):
    wait_until(lambda: messages(client.get("/logs")))

    assert client.get("/logs", params={"level": "ERROR"}).json() == {"items": []}


def test_since_needs_a_timezone(client):
    assert client.get("/logs", params={"since": "2026-12-02T14:00:00"}).status_code == 422
