from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID, uuid4


class ArtifactKind(StrEnum):
    SCRIPT = "script"
    WRAPPER = "wrapper"
    SOURCE = "source"
    NOTEBOOK = "notebook"
    BINARY = "binary"
    CONFIG = "config"
    DATA = "data"
    DOCUMENTATION = "documentation"
    UNKNOWN = "unknown"


class ArtifactStatus(StrEnum):
    ACTIVE = "active"
    MISSING = "missing"
    UNTRACKED = "untracked"
    DELETED = "deleted"


NOT_DELETED = [ArtifactStatus.ACTIVE, ArtifactStatus.MISSING, ArtifactStatus.UNTRACKED]


@dataclass(frozen=True, kw_only=True)
class ArtifactFilters:
    """Which artifacts to list. `None` matches everything."""

    statuses: list[ArtifactStatus] = field(default_factory=lambda: list(NOT_DELETED))
    kind: ArtifactKind | None = None
    language: str | None = None
    sensitive: bool | None = None
    path_contains: str | None = None  # any case, in the path inside the watched folder


@dataclass(kw_only=True)
class Artifact:
    # Identity
    id: UUID = field(default_factory=uuid4)

    # Location
    root: Path
    relative_path: Path

    # File on disk
    size: int
    modified_at: datetime
    hash: str | None = None  # None for files over the size limit
    file_id: str | None = None  # finds renames, see rules/identity.py. None if the drive has none
    fingerprint: int | None = None  # finds similar files, see rules/families.py. None for binary files
    error: str | None = None  # None if no error

    # Classification, see rules/classify.py
    kind: ArtifactKind = ArtifactKind.UNKNOWN
    language: str | None = None  # for code, e.g. Python
    confidence: float = 0
    reasons: list[str] = field(default_factory=list)  # why it got its kind
    sensitive_reason: str | None = None  # why it may hold secrets, None if it doesn't
    classifier_version: int = 0  # 0: not classified yet

    # Lifecycle
    status: ArtifactStatus = ArtifactStatus.ACTIVE
    status_changed_at: datetime
    first_seen: datetime
