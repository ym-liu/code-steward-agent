from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID, uuid4


class ScanTrigger(StrEnum):
    STARTUP = "startup"
    SCHEDULED = "scheduled"
    MANUAL = "manual"
    CONFIG_CHANGED = "config_changed"
    FOLDER_RETURNED = "folder_returned"  # a missing watched folder is back, e.g. a drive plugged in


class ScanStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


@dataclass(kw_only=True)
class ScanCounts:
    """Files per change, counted by a scan or a watcher batch."""

    created: int = 0
    modified: int = 0
    moved: int = 0
    deleted: int = 0
    skipped: int = 0


@dataclass(kw_only=True)
class ScanRun(ScanCounts):
    """One full or requested scan, saved with its counts. Watcher batches only get `ScanCounts`."""

    # Identity
    id: UUID = field(default_factory=uuid4)

    # Run
    trigger: ScanTrigger
    started_at: datetime
    finished_at: datetime | None = None  # None while running

    # Result
    status: ScanStatus = ScanStatus.RUNNING
    error: str | None = None  # None if no error


@dataclass(frozen=True, kw_only=True)
class FoundFile:
    """A file as a scan found it on disk."""

    relative_path: Path
    size: int
    modified_at: datetime
    hash: str | None  # None for files over the size limit
    file_id: str | None = None  # see FileStat


@dataclass(frozen=True, kw_only=True)
class ReportedChanges:
    """Paths reported as changed by hand, as if the watcher saw them."""

    accepted: list[Path]  # waiting for a batch
    ignored: list[Path]  # out of scope, like the watcher's filter would drop them


@dataclass(frozen=True, kw_only=True)
class ScanRequest:
    """A scan asked for through the API, waiting in the inbox."""

    paths: list[Path] | None = None  # None for a full scan
