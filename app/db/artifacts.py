from dataclasses import dataclass

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from app.db.rows import ArtifactRow

# Callers commit, so they can save many artifacts in one transaction.


def upsert_artifact(session: Session, row: ArtifactRow) -> None:
    """Insert the row, or update it if its ID exists."""
    session.merge(row)


def get_artifact(session: Session, artifact_id: str) -> ArtifactRow | None:
    return session.get(ArtifactRow, artifact_id)


@dataclass(frozen=True, kw_only=True)
class ArtifactRowFilters:
    """Filters left as `None` match everything."""

    statuses: list[str] | None = None
    kind: str | None = None
    language: str | None = None
    sensitive: bool | None = None
    path_contains: str | None = None  # in relative_path, any case


def list_artifacts(
    session: Session, filters: ArtifactRowFilters | None = None, *, limit: int | None = None, offset: int = 0
) -> list[ArtifactRow]:
    """Sorted by location."""
    query = _filter(select(ArtifactRow), filters or ArtifactRowFilters())
    query = query.order_by(ArtifactRow.root, ArtifactRow.relative_path).limit(limit).offset(offset)
    return list(session.scalars(query))


def count_artifacts(session: Session, filters: ArtifactRowFilters | None = None) -> int:
    query = _filter(select(func.count()).select_from(ArtifactRow), filters or ArtifactRowFilters())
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


def list_artifacts_changed_since(session: Session, root: str, status: str, since: str) -> list[ArtifactRow]:
    """Artifacts in `root` that got `status` at `since` or later."""
    query = select(ArtifactRow).where(
        ArtifactRow.status == status, ArtifactRow.status_changed_at >= since, ArtifactRow.root == root
    )
    return list(session.scalars(query))


def list_artifacts_with_hash(session: Session, file_hash: str, statuses: list[str]) -> list[ArtifactRow]:
    query = select(ArtifactRow).where(ArtifactRow.hash == file_hash, ArtifactRow.status.in_(statuses))
    return list(session.scalars(query))


def list_artifacts_named(session: Session, name: str, statuses: list[str]) -> list[ArtifactRow]:
    """`name` in lowercase."""
    query = select(ArtifactRow).where(ArtifactRow.name == name, ArtifactRow.status.in_(statuses))
    return list(session.scalars(query))


def _filter(query: Select, filters: ArtifactRowFilters) -> Select:
    if filters.statuses is not None:
        query = query.where(ArtifactRow.status.in_(filters.statuses))
    if filters.kind is not None:
        query = query.where(ArtifactRow.kind == filters.kind)
    if filters.language is not None:
        query = query.where(func.lower(ArtifactRow.language) == filters.language.lower())
    if filters.sensitive is not None:
        sensitive = ArtifactRow.sensitive_reason.is_not(None)
        query = query.where(sensitive if filters.sensitive else ~sensitive)
    if filters.path_contains is not None:
        query = query.where(ArtifactRow.relative_path.icontains(filters.path_contains, autoescape=True))
    return query
