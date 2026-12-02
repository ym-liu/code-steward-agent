from fastapi import APIRouter

from app.api.deps import AgentDep
from app.api.schemas.system import HealthResponse, StatusResponse
from app.services.models.agent import AgentStatus

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status")
def get_status(agent: AgentDep) -> StatusResponse:
    return _to_response(agent.status())


@router.post("/start", responses={409: {"description": "Not stopped"}})
def start_agent(agent: AgentDep) -> StatusResponse:
    agent.start()
    return _to_response(agent.status())


@router.post("/stop", responses={409: {"description": "Not running"}})
def stop_agent(agent: AgentDep) -> StatusResponse:
    agent.stop()
    return _to_response(agent.status())


def _to_response(agent_status: AgentStatus) -> StatusResponse:
    return StatusResponse.model_validate(agent_status)
