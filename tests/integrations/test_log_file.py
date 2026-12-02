import json
import logging
from pathlib import Path

from app.integrations.log_file import HideHomeFolder, JsonLinesFormatter, read_log_entries


def make_record(message, *args, exc_info=None):
    return logging.LogRecord("app.test", logging.WARNING, __file__, 1, message, args, exc_info)


def test_record_becomes_one_json_line():
    line = JsonLinesFormatter().format(make_record("Can't watch %s", "/data"))

    entry = json.loads(line)
    assert (entry["level"], entry["logger"], entry["message"]) == ("WARNING", "app.test", "Can't watch /data")
    assert entry["time"].endswith("+00:00")


def test_exception_goes_into_error():
    try:
        raise ZeroDivisionError("division by zero")
    except ZeroDivisionError as error:
        record = make_record("failed", exc_info=(type(error), error, error.__traceback__))

    assert "ZeroDivisionError" in json.loads(JsonLinesFormatter().format(record))["error"]


def test_home_folder_is_written_as_tilde():
    record = make_record("Can't watch %s", Path.home() / "scripts")

    HideHomeFolder().filter(record)

    assert record.getMessage() == f"Can't watch ~{Path('/scripts')}"


def test_entries_come_newest_first_across_rotated_files(tmp_path):
    path = tmp_path / "kamaji.log"
    (tmp_path / "kamaji.log.1").write_text('{"n": 1}\n{"n": 2}\n', encoding="utf-8")
    path.write_text('{"n": 3}\nnot json\n{"n": 4}\n', encoding="utf-8")

    assert [entry["n"] for entry in read_log_entries(path)] == [4, 3, 2, 1]


def test_missing_log_has_no_entries(tmp_path):
    assert list(read_log_entries(tmp_path / "kamaji.log")) == []
