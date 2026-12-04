from itertools import combinations
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

import yaml
from pathspec import GitIgnoreSpec
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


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


def _require_local_url(url: str) -> str:
    """Code never leaves this computer."""
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError(f"must be an http URL on this computer, e.g. http://127.0.0.1:11434, got {url}")
    return url


def _require_unique_topics(topics: list["TopicConfig"]) -> list["TopicConfig"]:
    ids = [topic.id for topic in topics]
    duplicates = {topic_id for topic_id in ids if ids.count(topic_id) > 1}
    if duplicates:
        raise ValueError(f"topic ids must be unique, got {', '.join(sorted(duplicates))} twice")
    if "other" in ids:
        raise ValueError('"other" is always added for files no topic fits, leave it out')
    return topics


FullPath = Annotated[Path, AfterValidator(_require_full_path)]
IgnorePattern = Annotated[str, AfterValidator(_require_ignore_pattern)]


class WatcherBatchConfig(BaseModel):
    """Watcher changes are scanned in batches, once one of these is reached."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_paths: int = Field(default=1000, gt=0)
    quiet_seconds: float = Field(default=2, gt=0)  # with no new changes
    max_wait_seconds: float = Field(default=30, gt=0)  # after the first change


class TopicConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")  # the library folder, e.g. data-processing
    description: str = Field(min_length=1)
    hints: list[Annotated[str, Field(pattern=r"^[a-z0-9]+$")]] = []  # words in file names or code, without AI


class AIConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    url: Annotated[str, AfterValidator(_require_local_url)] = "http://127.0.0.1:11434"
    model: str = "qwen3.5:4b-q4_K_M"
    max_cpu_percent: int = Field(default=50, gt=0, le=100)
    pause_on_battery: bool = True


DEFAULT_TOPICS = [
    TopicConfig(
        id="machine-learning",
        description="Training, testing or using machine learning models, and their datasets",
        hints=["torch", "tensorflow", "keras", "sklearn", "model", "train", "epoch", "dataset"],
    ),
    TopicConfig(
        id="data-processing",
        description="Reading, cleaning, converting or reporting data, e.g. CSV, JSON, Excel, logs, SQL",
        hints=["pandas", "csv", "json", "excel", "sql", "report", "log", "numpy"],
    ),
    TopicConfig(
        id="web-and-network",
        description="Web servers and apps, HTTP APIs, network clients, scraping",
        hints=["flask", "django", "fastapi", "express", "http", "requests", "server", "socket", "url"],
    ),
    TopicConfig(
        id="file-automation",
        description="Everyday automation: renaming, copying, backing up or cleaning files, e-mails, schedules",
        hints=["rename", "backup", "copy", "shutil", "cleanup", "email", "smtp", "schedule", "rsync"],
    ),
    TopicConfig(
        id="setup-and-deployment",
        description="Installing tools, setting up environments, building and deploying apps",
        hints=["install", "setup", "deploy", "docker", "build", "pip", "npm", "venv"],
    ),
    TopicConfig(
        id="developer-tools",
        description="Tools for writing code: git hooks, linters, test helpers, code generators",
        hints=["git", "hook", "lint", "pytest", "test", "coverage", "format"],
    ),
    TopicConfig(
        id="exercises",
        description="Coding exercises, algorithms, course assignments and small demos",
        hints=["leetcode", "solution", "algorithm", "exercise", "assignment", "lab", "homework", "hello"],
    ),
]


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # What to scan
    watched_folders: Annotated[list[FullPath], AfterValidator(_require_separate_folders)] = Field(min_length=1)
    deny_paths: list[FullPath] = []
    poll_folders: list[FullPath] = []  # watched folders on drives that send no file events, e.g. network drives
    poll_seconds: int = Field(default=300, ge=10)  # how often to look for changes in poll_folders
    ignore: list[IgnorePattern] = [".git/", "node_modules/", "__pycache__/", ".venv/"]
    max_file_size_mb: int = Field(default=100, gt=0)

    # When to scan
    full_scan_interval_days: int = Field(default=30, gt=0)
    watcher_batch: WatcherBatchConfig = WatcherBatchConfig()

    # Where to save
    database_path: FullPath = Path.home() / ".code-kamaji" / "kamaji.sqlite3"
    log_path: FullPath = Path.home() / ".code-kamaji" / "kamaji.log"

    # Organizing
    library_path: FullPath = Path.home() / "code-kamaji-library"  # never scanned, even inside a watched folder
    topics: Annotated[list[TopicConfig], AfterValidator(_require_unique_topics)] = DEFAULT_TOPICS
    ai: AIConfig = AIConfig()

    # What to log
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Testing
    allow_fake_events: bool = False

    @model_validator(mode="after")
    def _require_polled_folders_watched(self) -> "Config":
        for folder in self.poll_folders:
            if folder not in self.watched_folders:
                raise ValueError(f"poll folder {folder} must also be in watched_folders")
        return self

    @model_validator(mode="after")
    def _require_watched_folders_outside_library(self) -> "Config":
        for folder in self.watched_folders:
            if folder.is_relative_to(self.library_path):
                raise ValueError(f"watched folder {folder} is inside library_path, which is never scanned")
        return self


RESTART_SETTINGS = ["database_path", "log_path", "log_level", "allow_fake_events", "poll_seconds"]  # set at startup


def load_config(path: Path) -> Config:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Copy config.example.yaml to {path} and edit it.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ValueError(f"{path} isn't valid YAML: {error}") from error
    return Config.model_validate(data)


def find_changed_settings(old: Config, new: Config) -> list[str]:
    return [name for name in Config.model_fields if getattr(old, name) != getattr(new, name)]


class ConfigFile:
    """config.yaml, with the config read at startup and the last one applied. A failed `reload` changes nothing."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.startup = load_config(path)
        self._applied = self.startup

    @property
    def running(self) -> Config:
        """The config in use: the last one applied, with the startup values of `RESTART_SETTINGS`."""
        return self._applied.model_copy(update={name: getattr(self.startup, name) for name in RESTART_SETTINGS})

    def reload(self) -> Config:
        self._applied = load_config(self.path)
        return self._applied

    def restart_required(self) -> list[str]:
        """Settings applied since startup that only take effect after a restart."""
        return [name for name in RESTART_SETTINGS if getattr(self._applied, name) != getattr(self.startup, name)]
