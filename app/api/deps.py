from typing import Annotated

from fastapi import Depends, Request

from app.services.agent import Agent


def _get_agent(request: Request) -> Agent:
    return request.app.state.agent


AgentDep = Annotated[Agent, Depends(_get_agent)]
