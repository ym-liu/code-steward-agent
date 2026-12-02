from typing import Annotated

from fastapi import APIRouter, Body, status

from app.api.deps import AgentDep
from app.api.schemas.scans import CreateScanRequest, QueuedScanResponse

router = APIRouter(prefix="/scans", tags=["scans"])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {"description": "Not running"}, 422: {"description": "Paths out of scope"}},
)
def create_scan(agent: AgentDep, body: Annotated[CreateScanRequest | None, Body()] = None) -> QueuedScanResponse:
    """Queue a scan of `paths`, or a full scan without them. Repeats merge into one waiting scan.

    Every path must be in scope, or nothing is queued.
    """
    queued = agent.request_scan(body.paths if body else None)
    return QueuedScanResponse(paths=queued.paths)
