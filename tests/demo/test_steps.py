from datetime import UTC, datetime

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.api.schemas.explanations import AnswerResponse, ExplanationResponse
from app.main import create_app
from app.services.models.explanation import Answer, Evidence, Explanation
from app.services.models.scan import ScanRun, ScanTrigger
from app.services.repositories.explanations import ExplanationRepository
from app.services.repositories.scan_runs import ScanRunRepository
from demo import step1_scan, step2_files, step3_watch, step4_explain, step5_library, step6_logs
from demo.server import prepare_folder

ANSWER = Answer(
    summary="Sums sales per region",
    usage="python report.py sales.csv",
    inputs=["a CSV file"],
    outputs=[],
    topic="data-processing",
    evidence=[Evidence(line=12, claim="reads the CSV file")],
)


def test_steps_run_in_order_without_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("app.main.lower_priority", lambda: None)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    folder = tmp_path / "demo"

    with TestClient(create_app(prepare_folder(folder, ai=False))) as client:
        for step in (step1_scan, step2_files, step3_watch, step4_explain, step5_library, step6_logs):
            step.main(client)

    output = capsys.readouterr().out
    assert "14 new files" in output
    assert "deploy.sh                  script" in output
    assert "archive/report.py          variant" in output
    assert "backup/report_copy.py      duplicate" in output
    assert "Moved: same ID" in output
    assert "AI: off" in output
    assert "sales_average.ipynb        notebook" in output
    assert "weather/cities.py          keywords  web-and-network/weather/cities.py" in output
    assert "data/sales.csv             keywords  data-processing/run_report/data/sales.csv" in output
    assert "run_report.bat             keywords  data-processing/run_report/run_report.bat" in output
    assert "Copy 9 files" in output
    assert "update  reports/helpers.py         no match  other/helpers.py" in output
    assert "puts the old copy back" in output
    assert "Library run undone" in output
    assert "def shout" in (folder / "scripts" / "reports" / "helpers.py").read_text()
    assert "def shout" not in next((folder / "library").rglob("helpers.py")).read_text()


def test_prepare_folder_resets_an_old_demo(tmp_path):
    prepare_folder(tmp_path)
    (tmp_path / "scripts" / "mine.py").write_text("")
    git_file = tmp_path / "library" / ".git" / "object"
    git_file.parent.mkdir()
    git_file.write_text("")
    git_file.chmod(0o444)  # as git does

    prepare_folder(tmp_path)

    assert not (tmp_path / "scripts" / "mine.py").exists()
    assert list((tmp_path / "library").iterdir()) == []


def test_prepare_folder_keeps_only_the_ai_answers(tmp_path, engine):
    explanations = ExplanationRepository(engine)
    for file_hash, answer, error in (("good", ANSWER, None), ("failed", None, "not JSON")):
        explanations.save(
            Explanation(
                hash=file_hash,
                model="model",
                prompt_version="1",
                answer=answer,
                error=error,
                seconds=1,
                created_at=datetime.now(UTC),
            )
        )
    scan_runs = ScanRunRepository(engine)
    scan_run = ScanRun(trigger=ScanTrigger.STARTUP, started_at=datetime.now(UTC))
    scan_runs.save(scan_run)
    (tmp_path / "config.yaml").write_text("")

    prepare_folder(tmp_path)

    assert explanations.get("good", "model", "1") is not None
    assert explanations.get("failed", "model", "1") is None
    assert scan_runs.get(scan_run.id) is None


def test_prepare_folder_replaces_a_broken_db(tmp_path):
    prepare_folder(tmp_path)
    (tmp_path / "kamaji.sqlite3").write_text("not a DB" * 100)

    prepare_folder(tmp_path)

    assert not (tmp_path / "kamaji.sqlite3").exists()


def test_prepare_folder_refuses_a_folder_with_other_files(tmp_path):
    (tmp_path / "mine.py").write_text("")

    with pytest.raises(SystemExit):
        prepare_folder(tmp_path)

    assert (tmp_path / "mine.py").exists()


def test_step4_prints_the_answer(monkeypatch, capsys):
    explanation = ExplanationResponse(
        state="ready", reason=None, model="model", created_at=None, answer=AnswerResponse.model_validate(ANSWER)
    )
    replies = {
        "/system/status": {"ai": {"state": "done", "reason": None, "waiting": 0}},
        "/artifacts/1/explanation": explanation.model_dump(mode="json"),
    }
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json=replies[request.url.path]))
    monkeypatch.setattr(step4_explain, "find_file", lambda _client, _path: {"id": "1"})

    with httpx2.Client(transport=transport, base_url="http://demo") as client:
        step4_explain.main(client)

    output = capsys.readouterr().out
    assert "Sums sales per region" in output
    assert "- none" in output
    assert "Line 12: reads the CSV file" in output


def test_step4_says_why_the_ai_waits(monkeypatch, capsys):
    replies = {
        "/system/status": {"ai": {"state": "waiting_for_idle", "reason": "not enough free memory", "waiting": 4}},
        "/artifacts/1/explanation": {"state": "waiting"},
    }
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json=replies[request.url.path]))
    monkeypatch.setattr(step4_explain, "find_file", lambda _client, _path: {"id": "1"})
    monkeypatch.setattr(step4_explain, "BUSY_SECONDS", 0)

    with httpx2.Client(transport=transport, base_url="http://demo") as client:
        step4_explain.main(client)

    assert "Not explained yet: not enough free memory" in capsys.readouterr().out
