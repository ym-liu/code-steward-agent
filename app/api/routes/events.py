from fastapi import APIRouter, status

from app.api.deps import AgentDep
from app.api.schemas.events import ReportChangesRequest, ReportedChangesResponse

router = APIRouter(prefix="/events", tags=["testing"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, responses={409: {"description": "Not running"}})
def report_changes(agent: AgentDep, body: ReportChangesRequest) -> ReportedChangesResponse:
    """Pretend the watcher saw `paths` change. Only there when `allow_fake_events` is on in the config.

    Out-of-scope paths are ignored, like the watcher's filter does.
    """
    return ReportedChangesResponse.model_validate(agent.report_changes(body.paths))
