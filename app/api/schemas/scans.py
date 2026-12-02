from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.services.models.scan import ScanStatus, ScanTrigger


def _require_full_path(path: Path) -> Path:
    path = path.expanduser()
    if not path.is_absolute():
        raise ValueError(f"must be a full path, e.g. ~/scripts or C:/scripts, got {path}")
    return path


FullPath = Annotated[Path, AfterValidator(_require_full_path)]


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
