from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from app.services.models.scan import ScanRun


class AgentState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    STOPPING = "stopping"


@dataclass(frozen=True, kw_only=True)
class AgentStatus:
    state: AgentState
    running_scan: ScanRun | None  # full or requested scan, with its counts so far
    last_scan: ScanRun | None
    next_scan_at: datetime | None
    error: str | None  # last scan or batch error, None once one succeeds
    restart_required: list[str]  # settings changed by a reload that only apply after a restart

    # Watcher, empty while stopped
    watched_folders: list[Path]
    unwatched_folders: list[Path]  # missing or unreadable: only full scans see their changes
    waiting_changes: int  # changed paths waiting for a batch
