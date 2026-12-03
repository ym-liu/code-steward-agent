from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path


@dataclass(frozen=True, kw_only=True)
class Evidence:
    line: int
    claim: str  # what the line shows, e.g. "reads the CSV file"


@dataclass(frozen=True, kw_only=True)
class Answer:
    """What the AI says a file does, checked against the file."""

    summary: str
    usage: str  # the command to run it, "" if unclear
    inputs: list[str]
    outputs: list[str]
    topic: str  # a topic ID, see rules/topics.py
    evidence: list[Evidence]


@dataclass(frozen=True, kw_only=True)
class Explanation:
    """One per file content, model and prompt, so copies share it and an edit gets a new one."""

    hash: str
    model: str
    prompt_version: str
    answer: Answer | None  # None if the AI's answer failed the checks
    error: str | None  # why it failed
    seconds: float  # how long the model took
    created_at: datetime


class ExplanationState(StrEnum):
    READY = "ready"
    FAILED = "failed"  # the AI's answer failed the checks
    WAITING = "waiting"  # will be explained when the computer is idle
    SKIPPED = "skipped"  # won't be explained, see the reason


@dataclass(frozen=True, kw_only=True)
class ArtifactExplanation:
    state: ExplanationState
    reason: str | None  # why it's skipped or failed
    explanation: Explanation | None


class ExplainerState(StrEnum):
    STOPPED = "stopped"
    OFF = "off"  # AI is off in the config
    NOT_READY = "not_ready"  # Ollama isn't running, or the model isn't pulled
    WAITING_FOR_IDLE = "waiting_for_idle"  # CPU busy, low memory or on battery
    EXPLAINING = "explaining"
    DONE = "done"  # nothing waiting


@dataclass(frozen=True, kw_only=True)
class ExplainerStatus:
    state: ExplainerState
    reason: str | None  # why it's not ready or waiting
    model: str | None
    waiting: int  # different file contents still to explain
    current: Path | None  # the file being explained
