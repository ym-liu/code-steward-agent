from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import ArtifactRepositoryDep
from app.api.schemas.artifacts import ArtifactListResponse, ArtifactResponse
from app.services.models.artifact import NOT_DELETED, Artifact, ArtifactKind, ArtifactStatus

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


@router.get("")
def list_artifacts(
    artifacts: ArtifactRepositoryDep,
    status: Annotated[
        list[ArtifactStatus] | None, Query(description="Repeat for several. Default: all but deleted")
    ] = None,
    kind: ArtifactKind | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ArtifactListResponse:
    items, total = artifacts.list_page(statuses=status or NOT_DELETED, kind=kind, limit=limit, offset=offset)
    return ArtifactListResponse(items=[_to_response(artifact) for artifact in items], total=total)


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
        status=artifact.status,
        status_changed_at=artifact.status_changed_at,
        first_seen=artifact.first_seen,
    )
