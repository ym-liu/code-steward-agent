from fastapi import APIRouter, HTTPException, status

from app.api.deps import AgentDep
from app.api.schemas.system import HealthResponse, StatusResponse
from app.services.models.agent import AgentStatus

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status")
def get_status(agent: AgentDep) -> StatusResponse:
    return _to_response(agent.status())


@router.post("/start", responses={409: {"description": "Not stopped"}})
def start(agent: AgentDep) -> StatusResponse:
    if not agent.start():
        raise HTTPException(status.HTTP_409_CONFLICT, f"Can only start when stopped, it's {agent.status().state}")
    return _to_response(agent.status())


@router.post("/stop", responses={409: {"description": "Not running"}})
def stop(agent: AgentDep) -> StatusResponse:
    if not agent.stop():
        raise HTTPException(status.HTTP_409_CONFLICT, f"Can only stop when running, it's {agent.status().state}")
    return _to_response(agent.status())


def _to_response(agent_status: AgentStatus) -> StatusResponse:
    return StatusResponse.model_validate(agent_status)
