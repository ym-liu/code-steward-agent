from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.services.models.artifact import Artifact


class UnitKind(StrEnum):
    PROJECT = "project"  # a folder with a project file, e.g. pyproject.toml, copied whole
    FILES = "files"  # loose code files, with the files they run or import


@dataclass(frozen=True, kw_only=True)
class Unit:
    """Files that are copied together, so they still work in the library."""

    kind: UnitKind
    name: str  # the library folder, or the file name for a single loose file
    root: Path
    folder: Path  # inside the root: members keep their paths below it
    members: list[Artifact]

    @property
    def is_single_file(self) -> bool:
        return self.kind == UnitKind.FILES and len(self.members) == 1

    def path_in_unit(self, artifact: Artifact) -> PurePosixPath:
        return PurePosixPath(artifact.relative_path.relative_to(self.folder).as_posix())


@dataclass(frozen=True, kw_only=True)
class ManifestEntry:
    """Where a library file came from, from the library's manifest."""

    artifact_id: UUID
    source: Path
    hash: str  # of the content when it was copied


class TopicSource(StrEnum):
    """What decided a unit's topic."""

    AI = "ai"  # the most common topic in the AI's explanations
    HINTS = "hints"  # the topic whose hints matched the most words
    NOTHING = "nothing"  # no explanation and no hint: "other"


class PlanAction(StrEnum):
    COPY = "copy"  # not in the library yet
    UPDATE = "update"  # the source changed since it was copied
    KEEP = "keep"  # the library copy matches the source
    SKIP = "skip"  # with a reason


@dataclass(frozen=True, kw_only=True)
class PlannedFile:
    artifact_id: UUID
    source: Path
    hash: str | None
    action: PlanAction
    reason: str | None = None  # why it's skipped
    unit: PurePosixPath | None = None  # in the library: its unit's folder, or the file for a single file
    target: PurePosixPath | None = None  # in the library. `None` for a file that isn't placed
    topic: str | None = None
    topic_source: TopicSource | None = None


@dataclass(frozen=True, kw_only=True)
class Plan:
    """What a library run would do. Kept in memory until the next plan."""

    id: UUID
    created_at: datetime
    library_path: Path
    library_commit: str | None  # the library's last commit then. A run refuses the plan once it changed
    files: list[PlannedFile]

    @property
    def counts(self) -> dict[PlanAction, int]:
        counts = Counter(file.action for file in self.files)
        return {action: counts[action] for action in PlanAction}


@dataclass(frozen=True, kw_only=True)
class LibraryRun:
    """One plan carried out: a commit in the library's git repo."""

    commit: str
    created_at: datetime
    message: str  # e.g. "Copy 12 files, update 3"
    plan_id: UUID
    undone: bool


class WriterState(StrEnum):
    READY = "ready"
    COPYING = "copying"  # a run is in progress
    NO_GIT = "no_git"  # git isn't installed: plans work, runs don't


@dataclass(frozen=True, kw_only=True)
class WriterStatus:
    state: WriterState
    reason: str | None  # why there's no git, or why the last run failed
    plan_id: UUID | None  # of the run in progress
    done: int  # files written or skipped so far
    total: int  # files to copy or update
