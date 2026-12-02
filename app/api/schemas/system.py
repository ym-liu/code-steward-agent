from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.api.schemas.scans import ScanRunResponse
from app.services.models.agent import AgentState


class HealthResponse(BaseModel):
    status: Literal["ok"]


class StatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: AgentState
    last_scan: ScanRunResponse | None
    next_scan_at: datetime | None
    error: str | None
    restart_required: list[str]
