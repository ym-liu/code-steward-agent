from sqlalchemy import Select, and_, func, select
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


def list_artifacts_under(
    session: Session, root: str, relative_path: str, folder_prefix: str, statuses: list[str]
) -> list[ArtifactRow]:
    """The artifact at `relative_path`, plus every artifact whose path starts with `folder_prefix`, e.g. `tools/`."""
    # Two queries: with an OR, SQLite only uses the index for the root
    at_path = ArtifactRow.relative_path == relative_path
    # A range instead of LIKE, so SQLite can use the index: "tools/" <= path < "tools0"
    after_prefix = folder_prefix[:-1] + chr(ord(folder_prefix[-1]) + 1)
    under_path = and_(ArtifactRow.relative_path >= folder_prefix, ArtifactRow.relative_path < after_prefix)

    rows = []
    for condition in (at_path, under_path):
        query = select(ArtifactRow).where(ArtifactRow.root == root, ArtifactRow.status.in_(statuses), condition)
        rows += session.scalars(query.order_by(ArtifactRow.relative_path))
    return rows


def _filter(query: Select, statuses: list[str] | None, kind: str | None) -> Select:
    if statuses is not None:
        query = query.where(ArtifactRow.status.in_(statuses))
    if kind is not None:
        query = query.where(ArtifactRow.kind == kind)
    return query
