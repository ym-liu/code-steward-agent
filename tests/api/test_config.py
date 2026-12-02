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
