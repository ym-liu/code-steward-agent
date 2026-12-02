import json
from datetime import UTC, datetime

import pytest

from app.services.logs import LogReader
from app.services.models.log import LogLevel


def write_log(path, *entries):
    lines = [json.dumps(entry) if isinstance(entry, dict) else entry for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def entry(minute, level, message):
    return {"time": f"2026-12-02T14:{minute:02d}:00+00:00", "level": level, "logger": "app.x", "message": message}


@pytest.fixture
def reader(tmp_path):
    path = tmp_path / "kamaji.log"
    write_log(
        path,
        entry(1, "INFO", "Agent started"),
        entry(2, "WARNING", "Can't watch ~/usb"),
        '{"time": "broken"}',
        entry(3, "ERROR", "Background job failed: disk on fire"),
        entry(4, "INFO", "Scan completed"),
    )
    return LogReader(path)


def messages(entries):
    return [entry.message for entry in entries]


def test_newest_first_up_to_the_limit(reader):
    assert messages(reader.list_entries(limit=2)) == ["Scan completed", "Background job failed: disk on fire"]


def test_level_keeps_that_level_and_above(reader):
    entries = reader.list_entries(limit=10, level=LogLevel.WARNING)

    assert messages(entries) == ["Background job failed: disk on fire", "Can't watch ~/usb"]


def test_search_ignores_case(reader):
    assert messages(reader.list_entries(limit=10, search="WATCH")) == ["Can't watch ~/usb"]


def test_since_drops_older_entries(reader):
    entries = reader.list_entries(limit=10, since=datetime(2026, 12, 2, 14, 3, tzinfo=UTC))

    assert messages(entries) == ["Scan completed", "Background job failed: disk on fire"]


def test_lines_that_arent_entries_are_skipped(reader):
    assert len(reader.list_entries(limit=10)) == 4
