from datetime import datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.services.models.library import PlanAction, TopicSource, WriterState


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


class RunRequest(BaseModel):
    plan_id: UUID  # the latest plan, from POST /library/plan


class RunAcceptedResponse(BaseModel):
    plan_id: UUID


class WriterStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: WriterState
    reason: str | None  # why there's no git, or why the last run failed
    plan_id: UUID | None  # of the run in progress
    done: int
    total: int


class LibraryRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    commit: str
    created_at: datetime
    message: str
    plan_id: UUID
    undone: bool


class LibraryRunListResponse(BaseModel):
    status: WriterStatusResponse
    items: list[LibraryRunResponse]  # newest first


class UndoResponse(BaseModel):
    commit: str  # the new commit that undid the run
