from typing import Any, ClassVar

from sqlalchemy import REAL, Index, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column


class Base(MappedAsDataclass, DeclarativeBase, kw_only=True):
    # STRICT tables accept TEXT and REAL, not VARCHAR and FLOAT
    type_annotation_map: ClassVar[dict[Any, Any]] = {str: Text, float: REAL}


class ArtifactRow(Base):
    """Plain SQLite types only. Services convert it to `Artifact`."""

    __tablename__ = "artifacts"
    # STRICT: SQLite rejects wrong types instead of storing them
    __table_args__ = (
        Index("ix_artifacts_location", "root", "relative_path"),
        Index("ix_artifacts_name", "name"),
        Index("ix_artifacts_hash", "hash"),
        Index("ix_artifacts_status", "status", "status_changed_at"),
        {"sqlite_strict": True},
    )

    # Identity
    id: Mapped[str] = mapped_column(primary_key=True)  # UUID

    # Location
    root: Mapped[str]
    relative_path: Mapped[str]
    name: Mapped[str]  # file name in lowercase, to find variants

    # File on disk
    size: Mapped[int]
    modified_at: Mapped[str]  # ISO 8601 in UTC, e.g. "2026-11-29T14:03:00+00:00"
    hash: Mapped[str | None]
    file_id: Mapped[str | None]  # "drive:file", e.g. "2183513662:1125899906842735"
    fingerprint: Mapped[int | None]
    error: Mapped[str | None]

    # Classification
    kind: Mapped[str]
    language: Mapped[str | None]
    confidence: Mapped[float]
    reasons: Mapped[str]  # JSON list of text, e.g. '["extension .py"]'
    sensitive_reason: Mapped[str | None]
    classifier_version: Mapped[int]

    # Lifecycle
    status: Mapped[str]
    status_changed_at: Mapped[str]
    first_seen: Mapped[str]


class ScanRunRow(Base):
    """Plain SQLite types only. Services convert it to `ScanRun`."""

    __tablename__ = "scan_runs"
    __table_args__ = ({"sqlite_strict": True},)

    # Identity
    id: Mapped[str] = mapped_column(primary_key=True)  # UUID

    # Run
    trigger: Mapped[str]
    started_at: Mapped[str]  # ISO 8601 in UTC
    finished_at: Mapped[str | None]

    # Result
    status: Mapped[str]
    error: Mapped[str | None]

    # Counts
    created: Mapped[int]
    modified: Mapped[int]
    moved: Mapped[int]
    deleted: Mapped[int]
    skipped: Mapped[int]


class ExplanationRow(Base):
    """Plain SQLite types only. Services convert it to `Explanation`."""

    __tablename__ = "explanations"
    __table_args__ = ({"sqlite_strict": True},)

    # Identity: one per file content, model and prompt
    hash: Mapped[str] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(primary_key=True)
    prompt_version: Mapped[str] = mapped_column(primary_key=True)

    # Answer, all None if it failed
    summary: Mapped[str | None]
    usage: Mapped[str | None]
    inputs: Mapped[str | None]  # JSON list of text
    outputs: Mapped[str | None]  # JSON list of text
    topic: Mapped[str | None]
    evidence: Mapped[str | None]  # JSON list, e.g. '[{"line": 12, "claim": "reads the CSV"}]'
    error: Mapped[str | None]

    # Run
    seconds: Mapped[float]
    created_at: Mapped[str]  # ISO 8601 in UTC
