from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.db.rows import ArtifactRow, ExplanationRow

# Callers commit.


def upsert_explanation(session: Session, row: ExplanationRow) -> None:
    session.merge(row)


def get_explanation(session: Session, file_hash: str, model: str, prompt_version: str) -> ExplanationRow | None:
    return session.get(ExplanationRow, (file_hash, model, prompt_version))


def delete_explanation(session: Session, file_hash: str, model: str, prompt_version: str) -> None:
    row = get_explanation(session, file_hash, model, prompt_version)
    if row is not None:
        session.delete(row)


def list_explanations(
    session: Session, file_hashes: list[str], model: str, prompt_version: str
) -> list[ExplanationRow]:
    query = select(ExplanationRow).where(
        ExplanationRow.hash.in_(file_hashes),
        ExplanationRow.model == model,
        ExplanationRow.prompt_version == prompt_version,
    )
    return list(session.scalars(query))


@dataclass(frozen=True, kw_only=True)
class UnexplainedFilter:
    """Active, not sensitive artifacts with no explanation for this model and prompt."""

    max_sizes: dict[str, int]  # by kind
    model: str
    prompt_version: str
    skip_hashes: list[str]


def list_unexplained_artifacts(session: Session, which: UnexplainedFilter, *, limit: int) -> list[ArtifactRow]:
    """Newest first."""
    query = select(ArtifactRow).where(*_unexplained(which)).order_by(ArtifactRow.modified_at.desc()).limit(limit)
    return list(session.scalars(query))


def count_unexplained_hashes(session: Session, which: UnexplainedFilter) -> int:
    """Copies count once: they share an explanation."""
    query = select(func.count(func.distinct(ArtifactRow.hash))).where(*_unexplained(which))
    return session.scalar(query) or 0


def _unexplained(which: UnexplainedFilter) -> list[ColumnElement[bool]]:
    explained = exists().where(
        ExplanationRow.hash == ArtifactRow.hash,
        ExplanationRow.model == which.model,
        ExplanationRow.prompt_version == which.prompt_version,
    )
    return [
        ArtifactRow.status == "active",
        or_(*(and_(ArtifactRow.kind == kind, ArtifactRow.size <= size) for kind, size in which.max_sizes.items())),
        ArtifactRow.sensitive_reason.is_(None),
        ArtifactRow.hash.is_not(None),
        ArtifactRow.hash.not_in(which.skip_hashes),
        ~explained,
    ]
