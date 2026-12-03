from fastapi import APIRouter

from app.api.deps import AgentDep, ExplainerDep, ResourceMeterDep
from app.api.schemas.system import AIStatusResponse, HealthResponse, ResourcesResponse, StatusResponse
from app.services.agent import Agent
from app.services.explainer import Explainer
from app.services.resources import ResourceMeter

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/status")
def get_status(agent: AgentDep, explainer: ExplainerDep, meter: ResourceMeterDep) -> StatusResponse:
    return _to_response(agent, explainer, meter)


@router.post("/start", responses={409: {"description": "Not stopped"}})
def start_agent(agent: AgentDep, explainer: ExplainerDep, meter: ResourceMeterDep) -> StatusResponse:
    agent.start()
    return _to_response(agent, explainer, meter)


@router.post("/stop", responses={409: {"description": "Not running"}})
def stop_agent(agent: AgentDep, explainer: ExplainerDep, meter: ResourceMeterDep) -> StatusResponse:
    """Stops scans and AI explanations. An answer in progress is dropped."""
    agent.stop()
    return _to_response(agent, explainer, meter)


def _to_response(agent: Agent, explainer: Explainer, meter: ResourceMeter) -> StatusResponse:
    return StatusResponse.model_validate(
        {
            **vars(agent.status()),
            "ai": AIStatusResponse.model_validate(explainer.status()),
            "resources": ResourcesResponse.model_validate(meter.read()),
        }
    )
