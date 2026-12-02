from typing import Annotated

from fastapi import Depends, Request

from app.services.agent import Agent
from app.services.repositories.artifacts import ArtifactRepository


def _get_agent(request: Request) -> Agent:
    return request.app.state.agent


def _get_artifact_repository(request: Request) -> ArtifactRepository:
    return request.app.state.artifact_repository


AgentDep = Annotated[Agent, Depends(_get_agent)]
ArtifactRepositoryDep = Annotated[ArtifactRepository, Depends(_get_artifact_repository)]
