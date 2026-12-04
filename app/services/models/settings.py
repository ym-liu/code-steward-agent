from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any


@dataclass(frozen=True, kw_only=True)
class BatchLimits:
    """When a batch of watcher changes is ready: whichever comes first."""

    max_paths: int
    quiet: timedelta  # with no new changes
    max_wait: timedelta  # after the first change


@dataclass(frozen=True, kw_only=True)
class Topic:
    """A library folder for files about one subject."""

    id: str  # also the folder name, e.g. data-processing
    description: str  # for the AI
    hints: list[str]  # words in names or code that suggest it, used without AI


@dataclass(frozen=True, kw_only=True)
class AISettings:
    url: str  # Ollama on this computer
    model: str
    max_cpu_percent: float  # only start while the system's CPU use is under this
    pause_on_battery: bool


@dataclass(frozen=True, kw_only=True)
class Settings:
    """The config values the services run with. Main builds them from config.yaml."""

    # What to scan
    watched_folders: list[Path]
    deny_paths: list[Path]
    ignore: list[str]
    max_file_size: int  # bytes
    poll_folders: list[Path] = field(default_factory=list)  # watched folders whose drive sends no file events

    # When to scan
    full_scan_interval: timedelta
    watcher_batch: BatchLimits

    # Organizing
    library_path: Path  # where copies go, also in deny_paths
    topics: list[Topic] = field(default_factory=list)  # "other" is added after them
    ai: AISettings | None = None  # None: AI is off


@dataclass(frozen=True, kw_only=True)
class ConfigStatus:
    """The config in use, and how config.yaml differs from it now."""

    config: dict[str, Any]  # as in config.yaml, with defaults filled in and ~ expanded
    reload_needed: list[str]  # settings edited since the last reload
    restart_needed: list[str]  # settings edited that only apply after a restart
    file_error: str | None  # config.yaml is missing or invalid now, a reload would fail


@dataclass(frozen=True, kw_only=True)
class SettingsChanges:
    """What a reload changed."""

    changed: list[str]  # names of the changed settings
    added_folders: list[Path]
    removed_folders: list[Path]
    restart_required: list[str] = field(default_factory=list)  # changed, but only apply after a restart
