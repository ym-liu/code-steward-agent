import json
import os
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.artifacts import (
    ArtifactRowFilters,
    count_artifacts,
    get_artifact,
    list_artifacts,
    list_artifacts_changed_since,
    list_artifacts_in_root,
    list_artifacts_named,
    list_artifacts_under,
    list_artifacts_with_hash,
    upsert_artifact,
)
from app.db.rows import ArtifactRow
from app.services.models.artifact import Artifact, ArtifactFilters, ArtifactKind, ArtifactStatus
from app.services.repositories.times import format_time, parse_time


class ArtifactRepository:
    """Saves and loads `Artifact`s. Keeps `ArtifactRow` out of the rest of services."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, artifact: Artifact) -> None:
        self.save_all([artifact])

    def save_all(self, artifacts: list[Artifact]) -> None:
        """Save in one transaction: all or nothing."""
        with Session(self._engine) as session, session.begin():
            for artifact in artifacts:
                upsert_artifact(session, _to_row(artifact))

    def get(self, artifact_id: UUID) -> Artifact | None:
        with Session(self._engine) as session:
            row = get_artifact(session, str(artifact_id))
            if row is None:
                return None
            return to_artifact(row)

    def list_all(self, statuses: list[ArtifactStatus] | None = None) -> list[Artifact]:
        """With any of `statuses`, or every status if `None`."""
        filters = ArtifactRowFilters(statuses=None if statuses is None else [status.value for status in statuses])
        with Session(self._engine) as session:
            return [to_artifact(row) for row in list_artifacts(session, filters)]

    def list_page(self, filters: ArtifactFilters, *, limit: int, offset: int) -> tuple[list[Artifact], int]:
        """One page of matching artifacts, sorted by location, plus how many match in total."""
        row_filters = ArtifactRowFilters(
            statuses=[status.value for status in filters.statuses],
            kind=filters.kind.value if filters.kind else None,
            language=filters.language,
            sensitive=filters.sensitive,
            path_contains=filters.path_contains,
        )
        with Session(self._engine) as session:
            rows = list_artifacts(session, row_filters, limit=limit, offset=offset)
            total = count_artifacts(session, row_filters)
            return [to_artifact(row) for row in rows], total

    def list_in_root(self, root: Path, statuses: list[ArtifactStatus]) -> list[Artifact]:
        with Session(self._engine) as session:
            rows = list_artifacts_in_root(session, str(root), [status.value for status in statuses])
            return [to_artifact(row) for row in rows]

    def list_under(self, root: Path, paths: list[Path], statuses: list[ArtifactStatus]) -> list[Artifact]:
        """Artifacts at or under any of `paths`, which are inside `root`."""
        if root in paths:
            return self.list_in_root(root, statuses)

        status_values = [status.value for status in statuses]
        rows: list[ArtifactRow] = []
        with Session(self._engine) as session:
            for path in paths:
                relative_path = str(path.relative_to(root))  # same format as _to_row
                rows += list_artifacts_under(session, str(root), relative_path, relative_path + os.sep, status_values)
            return [to_artifact(row) for row in rows]

    def list_deleted_since(self, root: Path, since: datetime) -> list[Artifact]:
        """Artifacts in `root` marked deleted at `since` or later."""
        deleted, since_text = ArtifactStatus.DELETED.value, format_time(since)
        with Session(self._engine) as session:
            return [to_artifact(row) for row in list_artifacts_changed_since(session, str(root), deleted, since_text)]

    def list_with_hash(self, file_hash: str, statuses: list[ArtifactStatus]) -> list[Artifact]:
        with Session(self._engine) as session:
            rows = list_artifacts_with_hash(session, file_hash, [status.value for status in statuses])
            return [to_artifact(row) for row in rows]

    def list_named(self, name: str, statuses: list[ArtifactStatus]) -> list[Artifact]:
        """Artifacts whose file name is `name`, in any case."""
        with Session(self._engine) as session:
            rows = list_artifacts_named(session, name.lower(), [status.value for status in statuses])
            return [to_artifact(row) for row in rows]


def _to_row(artifact: Artifact) -> ArtifactRow:
    return ArtifactRow(
        id=str(artifact.id),
        root=str(artifact.root),
        relative_path=str(artifact.relative_path),
        name=artifact.relative_path.name.lower(),
        size=artifact.size,
        modified_at=format_time(artifact.modified_at),
        hash=artifact.hash,
        file_id=artifact.file_id,
        fingerprint=artifact.fingerprint,
        error=artifact.error,
        kind=artifact.kind.value,
        language=artifact.language,
        confidence=artifact.confidence,
        reasons=json.dumps(artifact.reasons),
        sensitive_reason=artifact.sensitive_reason,
        classifier_version=artifact.classifier_version,
        status=artifact.status.value,
        status_changed_at=format_time(artifact.status_changed_at),
        first_seen=format_time(artifact.first_seen),
    )


def to_artifact(row: ArtifactRow) -> Artifact:
    return Artifact(
        id=UUID(row.id),
        root=Path(row.root),
        relative_path=Path(row.relative_path),
        size=row.size,
        modified_at=parse_time(row.modified_at),
        hash=row.hash,
        file_id=row.file_id,
        fingerprint=row.fingerprint,
        error=row.error,
        kind=ArtifactKind(row.kind),
        language=row.language,
        confidence=row.confidence,
        reasons=json.loads(row.reasons),
        sensitive_reason=row.sensitive_reason,
        classifier_version=row.classifier_version,
        status=ArtifactStatus(row.status),
        status_changed_at=parse_time(row.status_changed_at),
        first_seen=parse_time(row.first_seen),
    )
