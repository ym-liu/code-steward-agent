def test_reload_applies_the_new_config(client, write_config):
    write_config(ignore=["build/"])

    response = client.post("/config/reload")

    assert response.status_code == 200
    assert response.json()["changed"] == ["ignore"]
    assert response.json()["restart_required"] == []


def test_reload_without_changes_changes_nothing(client):
    assert client.post("/config/reload").json()["changed"] == []


def test_invalid_config_is_rejected(client, write_config):
    write_config(max_file_size_mb=0)

    response = client.post("/config/reload")

    assert response.status_code == 422
    assert "max_file_size_mb" in response.json()["detail"]


def test_broken_yaml_is_rejected(client, write_config):
    write_config().write_text("watched_folders: [", encoding="utf-8")

    assert client.post("/config/reload").status_code == 422


def test_missing_config_is_rejected(client, write_config):
    write_config().unlink()

    assert client.post("/config/reload").status_code == 422


def test_new_database_path_needs_a_restart(client, write_config, tmp_path):
    write_config(database_path=(tmp_path / "other.sqlite3").as_posix())

    response = client.post("/config/reload")

    assert response.status_code == 200
    assert response.json()["restart_required"] == ["database_path"]
    assert client.get("/system/status").json()["restart_required"] == ["database_path"]


def test_config_shows_the_running_config_with_defaults(client):
    response = client.get("/config")

    assert response.status_code == 200
    body = response.json()
    assert body["config"]["full_scan_interval_days"] == 30
    assert (body["reload_needed"], body["restart_needed"], body["file_error"]) == ([], [], None)


def test_config_shows_edits_waiting_for_a_reload_or_restart(client, write_config):
    write_config(ignore=["build/"], log_level="DEBUG")

    body = client.get("/config").json()

    assert (body["reload_needed"], body["restart_needed"]) == (["ignore"], ["log_level"])
    client.post("/config/reload")
    body = client.get("/config").json()
    assert (body["reload_needed"], body["restart_needed"]) == ([], ["log_level"])
    assert (body["config"]["ignore"], body["config"]["log_level"]) == (["build/"], "INFO")


def test_config_shows_a_broken_file(client, write_config):
    write_config(max_file_size_mb=0)

    body = client.get("/config").json()

    assert "max_file_size_mb" in body["file_error"]
    assert body["config"]["max_file_size_mb"] == 100
