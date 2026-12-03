from datetime import datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel

from app.services.models.artifact import ArtifactKind, ArtifactStatus
from app.services.models.family import FamilyRelation


class ArtifactResponse(BaseModel):
    # Identity
    id: UUID

    # Location
    path: Path  # full path
    root: Path  # watched folder it's in

    # File on disk
    size: int
    modified_at: datetime
    hash: str | None
    error: str | None

    # Classification
    kind: ArtifactKind
    language: str | None  # for code, e.g. Python
    confidence: float  # 0 to 1
    reasons: list[str]  # why it got its kind
    sensitive: bool  # may hold secrets: never copied to the library or shown to AI
    sensitive_reason: str | None

    # Lifecycle
    status: ArtifactStatus
    status_changed_at: datetime
    first_seen: datetime


class FamilyMemberResponse(BaseModel):
    id: UUID
    path: Path
    relation: FamilyRelation
    modified_at: datetime


class ArtifactDetailResponse(ArtifactResponse):
    family: list[FamilyMemberResponse]  # mainline first, then duplicates, then variants. Includes this artifact


class ArtifactListResponse(BaseModel):
    items: list[ArtifactResponse]
    total: int  # matching artifacts across all pages
