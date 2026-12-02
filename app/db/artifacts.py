from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db.rows import ArtifactRow

# Callers commit, so they can save many artifacts in one transaction.


def upsert_artifact(session: Session, row: ArtifactRow) -> None:
    """Insert the row, or update it if its ID exists."""
    session.merge(row)


def get_artifact(session: Session, artifact_id: str) -> ArtifactRow | None:
    return session.get(ArtifactRow, artifact_id)


def list_artifacts(
    session: Session,
    *,
    statuses: list[str] | None = None,
    kind: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ArtifactRow]:
    """Sorted by location. Filters left as `None` match everything."""
    query = _filter(select(ArtifactRow), statuses, kind)
    query = query.order_by(ArtifactRow.root, ArtifactRow.relative_path).limit(limit).offset(offset)
    return list(session.scalars(query))


def count_artifacts(session: Session, *, statuses: list[str] | None = None, kind: str | None = None) -> int:
    query = _filter(select(func.count()).select_from(ArtifactRow), statuses, kind)
    return session.scalar(query) or 0


def list_artifacts_in_root(session: Session, root: str, statuses: list[str]) -> list[ArtifactRow]:
    query = (
        select(ArtifactRow)
        .where(ArtifactRow.root == root, ArtifactRow.status.in_(statuses))
        .order_by(ArtifactRow.relative_path)
    )
    return list(session.scalars(query))


def _filter(query: Select, statuses: list[str] | None, kind: str | None) -> Select:
    if statuses is not None:
        query = query.where(ArtifactRow.status.in_(statuses))
    if kind is not None:
        query = query.where(ArtifactRow.kind == kind)
    return query
