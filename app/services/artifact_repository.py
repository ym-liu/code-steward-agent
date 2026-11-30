from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.artifacts import get_artifact, list_artifacts, upsert_artifact
from app.db.rows import ArtifactRow
from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus


class ArtifactRepository:
    """Saves and loads `Artifact`s. Keeps `ArtifactRow` out of the rest of services."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, artifact: Artifact) -> None:
        with Session(self._engine) as session, session.begin():
            upsert_artifact(session, _to_row(artifact))

    def get(self, artifact_id: UUID) -> Artifact | None:
        with Session(self._engine) as session:
            row = get_artifact(session, str(artifact_id))
            if row is None:
                return None
            return _to_artifact(row)

    def list_all(self) -> list[Artifact]:
        with Session(self._engine) as session:
            return [_to_artifact(row) for row in list_artifacts(session)]


def _to_row(artifact: Artifact) -> ArtifactRow:
    return ArtifactRow(
        id=str(artifact.id),
        root=str(artifact.root),
        relative_path=str(artifact.relative_path),
        size=artifact.size,
        modified_at=_format_time(artifact.modified_at),
        hash=artifact.hash,
        error=artifact.error,
        kind=artifact.kind.value,
        classifier_version=artifact.classifier_version,
        status=artifact.status.value,
        status_changed_at=_format_time(artifact.status_changed_at),
        first_seen=_format_time(artifact.first_seen),
    )


def _to_artifact(row: ArtifactRow) -> Artifact:
    return Artifact(
        id=UUID(row.id),
        root=Path(row.root),
        relative_path=Path(row.relative_path),
        size=row.size,
        modified_at=datetime.fromisoformat(row.modified_at),
        hash=row.hash,
        error=row.error,
        kind=ArtifactKind(row.kind),
        classifier_version=row.classifier_version,
        status=ArtifactStatus(row.status),
        status_changed_at=datetime.fromisoformat(row.status_changed_at),
        first_seen=datetime.fromisoformat(row.first_seen),
    )


def _format_time(time: datetime) -> str:
    """Format as UTC, so times sort correctly as text."""
    if time.tzinfo is None:
        raise ValueError(f"time must have a timezone, got {time}")
    return time.astimezone(UTC).isoformat()
