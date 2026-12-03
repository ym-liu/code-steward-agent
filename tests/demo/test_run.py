from fastapi.testclient import TestClient

from app.main import create_app
from demo.run import prepare_workspace, walk_through


def test_demo_walks_through_without_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    config_path = prepare_workspace(tmp_path)

    with TestClient(create_app(config_path)) as client:
        walk_through(client, tmp_path)

    output = capsys.readouterr().out
    assert "deploy.sh                  script" in output
    assert "archive/report.py          variant" in output
    assert "backup/report_copy.py      duplicate" in output
    assert "run_report.bat             data-processing/run_report/run_report.bat" in output
    assert "Copy 4 files" in output
