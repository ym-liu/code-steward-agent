from datetime import datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.paths import FullPath
from app.services.models.scan import ScanStatus, ScanTrigger


class CreateScanRequest(BaseModel):
    paths: list[FullPath] | None = Field(default=None, min_length=1)  # None for a full scan


class QueuedScanResponse(BaseModel):
    paths: list[Path] | None  # None for a full scan


class ScanRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # Identity
    id: UUID

    # Run
    trigger: ScanTrigger
    started_at: datetime
    finished_at: datetime | None

    # Result
    status: ScanStatus
    error: str | None

    # Counts
    created: int
    modified: int
    moved: int
    deleted: int
    skipped: int
