from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.services.models.scan import ScanRun


class AgentState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    STOPPING = "stopping"


@dataclass(frozen=True, kw_only=True)
class AgentStatus:
    state: AgentState
    last_scan: ScanRun | None
    next_scan_at: datetime | None
    error: str | None  # last scan or batch error, None once one succeeds
    restart_required: list[str]  # settings changed by a reload that only apply after a restart
