from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.api.schemas.scans import ScanRunResponse
from app.services.models.agent import AgentState
from app.services.models.explanation import ExplainerState


class HealthResponse(BaseModel):
    status: Literal["ok"]


class AIStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: ExplainerState
    reason: str | None  # why it's not ready or waiting
    model: str | None
    waiting: int  # scripts and wrappers still to explain
    current: Path | None  # the file being explained


class ResourcesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cpu_percent: float  # since the last status, of all cores
    memory_mb: float
    db_size_mb: float
    log_size_mb: float
    ollama_memory_mb: float | None  # None if Ollama isn't running


class StatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: AgentState
    running_scan: ScanRunResponse | None  # full or requested scan, with its counts so far
    last_scan: ScanRunResponse | None
    next_scan_at: datetime | None
    error: str | None
    restart_required: list[str]

    # Watcher, empty while stopped
    watched_folders: list[Path]
    unwatched_folders: list[Path]  # missing or unreadable: only full scans see their changes
    waiting_changes: int

    ai: AIStatusResponse
    resources: ResourcesResponse  # Code Kamaji's own use
