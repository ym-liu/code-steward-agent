import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

MAX_BYTES = 5 * 1024 * 1024  # per file
BACKUP_COUNT = 3  # older files kept, e.g. kamaji.log.1


class JsonLinesFormatter(logging.Formatter):
    """One JSON object per line, e.g. `{"time": "...", "level": "INFO", "logger": "app.services.agent", ...}`."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry)


class HideHomeFolder(logging.Filter):
    """Writes the home folder as `~`, so log lines can be shared without the user's name."""

    def __init__(self) -> None:
        super().__init__()
        home = Path.home()
        self._homes = [str(home), home.as_posix()]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for home in self._homes:
            message = message.replace(home, "~")
        record.msg, record.args = message, None
        return True


def open_log_file(path: Path) -> logging.Handler:
    """A handler that writes JSON Lines to `path` and rotates it at `MAX_BYTES`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
    handler.setFormatter(JsonLinesFormatter())
    return handler


def read_log_entries(path: Path) -> Iterator[dict[str, Any]]:
    """Entries newest first, across the rotated files. Lines that aren't JSON are skipped."""
    files = [path, *(path.with_name(f"{path.name}.{number}") for number in range(1, BACKUP_COUNT + 1))]
    for file in files:
        try:
            lines = file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        for line in reversed(lines):
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue
