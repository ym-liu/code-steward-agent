from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import ArtifactRepositoryDep, ExplainerDep, FamilyFinderDep
from app.api.schemas.artifacts import (
    ArtifactDetailResponse,
    ArtifactListResponse,
    ArtifactResponse,
    FamilyMemberResponse,
)
from app.api.schemas.explanations import AnswerResponse, ExplanationResponse
from app.services.models.artifact import NOT_DELETED, Artifact, ArtifactFilters, ArtifactKind, ArtifactStatus
from app.services.models.explanation import ArtifactExplanation, ExplanationState
from app.services.repositories.artifacts import ArtifactRepository

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


@router.get("")
def list_artifacts(
    artifacts: ArtifactRepositoryDep,
    status: Annotated[
        list[ArtifactStatus] | None, Query(description="Repeat for several. Default: all but deleted")
    ] = None,
    kind: ArtifactKind | None = None,
    language: Annotated[str | None, Query(description="Any case, e.g. python")] = None,
    sensitive: bool | None = None,
    path_contains: Annotated[str | None, Query(description="Text in the path inside the watched folder")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ArtifactListResponse:
    filters = ArtifactFilters(
        statuses=status or NOT_DELETED,
        kind=kind,
        language=language,
        sensitive=sensitive,
        path_contains=path_contains,
    )
    items, total = artifacts.list_page(filters, limit=limit, offset=offset)
    return ArtifactListResponse(items=[_to_response(artifact) for artifact in items], total=total)


@router.get("/{artifact_id}", responses={404: {"description": "No artifact with this ID"}})
def get_artifact(
    artifacts: ArtifactRepositoryDep, families: FamilyFinderDep, artifact_id: UUID
) -> ArtifactDetailResponse:
    """One artifact with its family: copies and variants of the same file."""
    artifact = _get_or_404(artifacts, artifact_id)
    family = [
        FamilyMemberResponse(
            id=member.artifact.id,
            path=member.artifact.root / member.artifact.relative_path,
            relation=member.relation,
            modified_at=member.artifact.modified_at,
        )
        for member in families.find(artifact).members
    ]
    return ArtifactDetailResponse(**_to_response(artifact).model_dump(), family=family)


@router.get("/{artifact_id}/explanation", responses={404: {"description": "No artifact with this ID"}})
def get_explanation(
    artifacts: ArtifactRepositoryDep, explainer: ExplainerDep, artifact_id: UUID
) -> ExplanationResponse:
    """What the local AI says the file does. Scripts, wrappers and notebooks, explained while the computer is idle."""
    return _to_explanation_response(explainer.find_explanation(_get_or_404(artifacts, artifact_id)))


@router.post(
    "/{artifact_id}/explanation",
    status_code=status.HTTP_202_ACCEPTED,
    responses={404: {"description": "No artifact with this ID"}, 409: {"description": "This file isn't explained"}},
)
def explain_again(artifacts: ArtifactRepositoryDep, explainer: ExplainerDep, artifact_id: UUID) -> ExplanationResponse:
    """Explain the file again, e.g. after a failed or poor answer. It waits its turn, newest files first."""
    found = explainer.explain_again(_get_or_404(artifacts, artifact_id))
    if found.state == ExplanationState.SKIPPED:
        raise HTTPException(status.HTTP_409_CONFLICT, found.reason)
    return _to_explanation_response(found)


def _to_explanation_response(found: ArtifactExplanation) -> ExplanationResponse:
    explanation = found.explanation
    return ExplanationResponse(
        state=found.state,
        reason=found.reason,
        model=explanation.model if explanation else None,
        created_at=explanation.created_at if explanation else None,
        answer=AnswerResponse.model_validate(explanation.answer) if explanation and explanation.answer else None,
    )


def _get_or_404(artifacts: ArtifactRepository, artifact_id: UUID) -> Artifact:
    artifact = artifacts.get(artifact_id)
    if artifact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No artifact with ID {artifact_id}")
    return artifact


def _to_response(artifact: Artifact) -> ArtifactResponse:
    return ArtifactResponse(
        id=artifact.id,
        path=artifact.root / artifact.relative_path,
        root=artifact.root,
        size=artifact.size,
        modified_at=artifact.modified_at,
        hash=artifact.hash,
        error=artifact.error,
        kind=artifact.kind,
        language=artifact.language,
        confidence=artifact.confidence,
        reasons=artifact.reasons,
        sensitive=artifact.sensitive_reason is not None,
        sensitive_reason=artifact.sensitive_reason,
        status=artifact.status,
        status_changed_at=artifact.status_changed_at,
        first_seen=artifact.first_seen,
    )
