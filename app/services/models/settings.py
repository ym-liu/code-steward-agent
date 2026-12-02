from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path


@dataclass(frozen=True, kw_only=True)
class BatchLimits:
    """When a batch of watcher changes is ready: whichever comes first."""

    max_paths: int
    quiet: timedelta  # with no new changes
    max_wait: timedelta  # after the first change


@dataclass(frozen=True, kw_only=True)
class Settings:
    """The config values the services run with. Main builds them from config.yaml."""

    # What to scan
    watched_folders: list[Path]
    deny_paths: list[Path]
    ignore: list[str]
    max_file_size: int  # bytes

    # When to scan
    full_scan_interval: timedelta
    watcher_batch: BatchLimits


@dataclass(frozen=True, kw_only=True)
class SettingsChanges:
    """What a reload changed."""

    changed: list[str]  # names of the changed settings
    added_folders: list[Path]
    removed_folders: list[Path]
    restart_required: list[str] = field(default_factory=list)  # changed, but only apply after a restart
