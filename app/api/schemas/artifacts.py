from datetime import datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel

from app.services.models.artifact import ArtifactKind, ArtifactStatus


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

    # Lifecycle
    status: ArtifactStatus
    status_changed_at: datetime
    first_seen: datetime


class ArtifactListResponse(BaseModel):
    items: list[ArtifactResponse]
    total: int  # matching artifacts across all pages
