from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.services.models.scan import ScanStatus, ScanTrigger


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
