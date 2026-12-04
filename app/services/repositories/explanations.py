import json
from dataclasses import asdict

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.explanations import (
    UnexplainedFilter,
    count_unexplained_hashes,
    delete_explanation,
    get_explanation,
    list_explanations,
    list_unexplained_artifacts,
    upsert_explanation,
)
from app.db.rows import ExplanationRow
from app.services.models.artifact import Artifact
from app.services.models.explanation import Answer, Evidence, Explanation
from app.services.repositories.artifacts import to_artifact
from app.services.repositories.times import format_time, parse_time
from app.services.rules.explanations import MAX_FILE_SIZES


class ExplanationRepository:
    """Saves and loads `Explanation`s, and finds the files that still need one."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, explanation: Explanation) -> None:
        with Session(self._engine) as session, session.begin():
            upsert_explanation(session, _to_row(explanation))

    def get(self, file_hash: str, model: str, prompt_version: str) -> Explanation | None:
        with Session(self._engine) as session:
            row = get_explanation(session, file_hash, model, prompt_version)
            return _to_explanation(row) if row else None

    def delete(self, file_hash: str, model: str, prompt_version: str) -> None:
        with Session(self._engine) as session, session.begin():
            delete_explanation(session, file_hash, model, prompt_version)

    def list_ready(self, file_hashes: list[str], model: str, prompt_version: str) -> dict[str, Answer]:
        """The answers that passed the checks, by file hash."""
        with Session(self._engine) as session:
            rows = list_explanations(session, file_hashes, model, prompt_version)
            explanations = [_to_explanation(row) for row in rows]
        return {item.hash: item.answer for item in explanations if item.answer is not None}

    def find_next(self, model: str, prompt_version: str, skip_hashes: set[str]) -> tuple[Artifact | None, int]:
        """The newest file to explain, and how many different contents are waiting."""
        which = UnexplainedFilter(
            max_sizes={kind.value: size for kind, size in MAX_FILE_SIZES.items()},
            model=model,
            prompt_version=prompt_version,
            skip_hashes=sorted(skip_hashes),
        )
        with Session(self._engine) as session:
            rows = list_unexplained_artifacts(session, which, limit=1)
            waiting = count_unexplained_hashes(session, which)
            return (to_artifact(rows[0]) if rows else None), waiting


def _to_row(explanation: Explanation) -> ExplanationRow:
    answer = explanation.answer
    return ExplanationRow(
        hash=explanation.hash,
        model=explanation.model,
        prompt_version=explanation.prompt_version,
        summary=answer.summary if answer else None,
        usage=answer.usage if answer else None,
        inputs=json.dumps(answer.inputs) if answer else None,
        outputs=json.dumps(answer.outputs) if answer else None,
        topic=answer.topic if answer else None,
        evidence=json.dumps([asdict(item) for item in answer.evidence]) if answer else None,
        error=explanation.error,
        seconds=explanation.seconds,
        created_at=format_time(explanation.created_at),
    )


def _to_explanation(row: ExplanationRow) -> Explanation:
    answer = None
    if row.summary is not None:
        answer = Answer(
            summary=row.summary,
            usage=row.usage or "",
            inputs=json.loads(row.inputs or "[]"),
            outputs=json.loads(row.outputs or "[]"),
            topic=row.topic or "other",
            evidence=[Evidence(**item) for item in json.loads(row.evidence or "[]")],
        )
    return Explanation(
        hash=row.hash,
        model=row.model,
        prompt_version=row.prompt_version,
        answer=answer,
        error=row.error,
        seconds=row.seconds,
        created_at=parse_time(row.created_at),
    )
