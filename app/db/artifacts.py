from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rows import ArtifactRow

# Callers commit, so they can save many artifacts in one transaction.


def upsert_artifact(session: Session, row: ArtifactRow) -> None:
    """Insert the row, or update it if its ID exists."""
    session.merge(row)


def get_artifact(session: Session, artifact_id: str) -> ArtifactRow | None:
    return session.get(ArtifactRow, artifact_id)


def list_artifacts(session: Session) -> list[ArtifactRow]:
    query = select(ArtifactRow).order_by(ArtifactRow.root, ArtifactRow.relative_path)
    return list(session.scalars(query))
