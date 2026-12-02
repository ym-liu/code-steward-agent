from itertools import combinations
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pathspec import GitIgnoreSpec
from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _require_full_path(path: Path) -> Path:
    path = path.expanduser()
    if not path.is_absolute():
        raise ValueError(f"must be a full path, e.g. ~/scripts or C:/scripts, got {path}")
    return path


def _require_separate_folders(folders: list[Path]) -> list[Path]:
    """A file in two watched folders would be tracked twice, once per folder."""
    for folder, other in combinations(folders, 2):
        if folder.is_relative_to(other) or other.is_relative_to(folder):
            raise ValueError(f"watched folders can't be inside each other, got {folder} and {other}")
    return folders


def _require_ignore_pattern(pattern: str) -> str:
    GitIgnoreSpec.from_lines([pattern])  # raises ValueError if invalid
    return pattern


FullPath = Annotated[Path, AfterValidator(_require_full_path)]
IgnorePattern = Annotated[str, AfterValidator(_require_ignore_pattern)]


class WatcherBatchConfig(BaseModel):
    """Watcher changes are scanned in batches, once one of these is reached."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_paths: int = Field(default=1000, gt=0)
    quiet_seconds: float = Field(default=2, gt=0)  # with no new changes
    max_wait_seconds: float = Field(default=30, gt=0)  # after the first change


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # What to scan
    watched_folders: Annotated[list[FullPath], AfterValidator(_require_separate_folders)] = Field(min_length=1)
    deny_paths: list[FullPath] = []
    ignore: list[IgnorePattern] = [".git/", "node_modules/", "__pycache__/", ".venv/"]
    max_file_size_mb: int = Field(default=100, gt=0)

    # When to scan
    full_scan_interval_days: int = Field(default=30, gt=0)
    watcher_batch: WatcherBatchConfig = WatcherBatchConfig()

    # Where to save
    database_path: FullPath = Path.home() / ".code-kamaji" / "kamaji.sqlite3"
    log_path: FullPath = Path.home() / ".code-kamaji" / "kamaji.log"

    # What to log
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Testing
    allow_fake_events: bool = False


def load_config(path: Path) -> Config:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Copy config.example.yaml to {path} and edit it.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ValueError(f"{path} isn't valid YAML: {error}") from error
    return Config.model_validate(data)
