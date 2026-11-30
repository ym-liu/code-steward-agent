from typing import Any, ClassVar

from sqlalchemy import Text
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column


class Base(MappedAsDataclass, DeclarativeBase, kw_only=True):
    type_annotation_map: ClassVar[dict[Any, Any]] = {str: Text}  # STRICT tables accept TEXT, not VARCHAR


class ArtifactRow(Base):
    """Plain SQLite types only. Services convert it to `Artifact`."""

    __tablename__ = "artifacts"
    # STRICT: SQLite rejects wrong types instead of storing them
    __table_args__ = ({"sqlite_strict": True},)

    # Identity
    id: Mapped[str] = mapped_column(primary_key=True)  # UUID

    # Location
    root: Mapped[str]
    relative_path: Mapped[str]

    # File on disk
    size: Mapped[int]
    modified_at: Mapped[str]  # ISO 8601 in UTC, e.g. "2026-11-29T14:03:00+00:00"
    hash: Mapped[str | None]
    error: Mapped[str | None]

    # Classification
    kind: Mapped[str]
    classifier_version: Mapped[int]

    # Lifecycle
    status: Mapped[str]
    status_changed_at: Mapped[str]
    first_seen: Mapped[str]
