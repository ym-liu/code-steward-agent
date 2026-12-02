from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from app.integrations.log_file import read_log_entries
from app.services.models.log import LEVEL_ORDER, LogEntry, LogLevel


class LogReader:
    """Reads Code Kamaji's own log file, newest first."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def list_entries(
        self,
        *,
        limit: int,
        level: LogLevel | None = None,
        search: str | None = None,
        since: datetime | None = None,
    ) -> list[LogEntry]:
        """At most `limit` entries at `level` or above, containing `search` (any case), not older than `since`."""
        entries = []
        for entry in self._read():
            if since is not None and entry.time < since:
                break  # newest first, so the rest is older
            if level is not None and LEVEL_ORDER.index(entry.level) < LEVEL_ORDER.index(level):
                continue
            if search is not None and search.casefold() not in entry.message.casefold():
                continue
            entries.append(entry)
            if len(entries) == limit:
                break
        return entries

    def _read(self) -> Iterator[LogEntry]:
        for data in read_log_entries(self._path):
            entry = _to_entry(data)
            if entry is not None:
                yield entry


def _to_entry(data: dict[str, Any]) -> LogEntry | None:
    """`None` if a line isn't one of ours, e.g. edited by hand."""
    try:
        return LogEntry(
            time=datetime.fromisoformat(data["time"]),
            level=LogLevel(data["level"]),
            logger=data["logger"],
            message=data["message"],
            error=data.get("error"),
        )
    except (KeyError, TypeError, ValueError):
        return None
