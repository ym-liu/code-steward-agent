from fastapi import APIRouter

from app.api.deps import AgentDep, ExplainerDep
from app.api.schemas.system import AIStatusResponse, HealthResponse, StatusResponse
from app.services.agent import Agent
from app.services.explainer import Explainer

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status")
def get_status(agent: AgentDep, explainer: ExplainerDep) -> StatusResponse:
    return _to_response(agent, explainer)


@router.post("/start", responses={409: {"description": "Not stopped"}})
def start_agent(agent: AgentDep, explainer: ExplainerDep) -> StatusResponse:
    agent.start()
    return _to_response(agent, explainer)


@router.post("/stop", responses={409: {"description": "Not running"}})
def stop_agent(agent: AgentDep, explainer: ExplainerDep) -> StatusResponse:
    """Stops scans and AI explanations. An answer in progress is dropped."""
    agent.stop()
    return _to_response(agent, explainer)


def _to_response(agent: Agent, explainer: Explainer) -> StatusResponse:
    agent_status = agent.status()
    return StatusResponse.model_validate(
        {**vars(agent_status), "ai": AIStatusResponse.model_validate(explainer.status())}
    )
