from datetime import datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.services.models.library import PlanAction, TopicSource


class PlannedFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    artifact_id: UUID
    source: Path
    action: PlanAction
    reason: str | None
    unit: str | None  # in the library: the unit's folder, or the file for a single file
    target: str | None  # in the library
    topic: str | None
    topic_source: TopicSource | None


class PlanResponse(BaseModel):
    id: UUID
    created_at: datetime
    counts: dict[PlanAction, int]


class PlanPageResponse(PlanResponse):
    items: list[PlannedFileResponse]
    total: int  # matching the filter
