from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.services.agent import Agent
from app.services.explainer import Explainer
from app.services.families import FamilyFinder
from app.services.library_writer import LibraryWriter
from app.services.logs import LogReader
from app.services.models.settings import ConfigStatus, SettingsChanges
from app.services.planner import Planner
from app.services.repositories.artifacts import ArtifactRepository
from app.services.resources import ResourceMeter


def _get_agent(request: Request) -> Agent:
    return request.app.state.agent


def _get_artifact_repository(request: Request) -> ArtifactRepository:
    return request.app.state.artifact_repository


def _get_explainer(request: Request) -> Explainer:
    return request.app.state.explainer


def _get_family_finder(request: Request) -> FamilyFinder:
    return request.app.state.family_finder


def _get_library_writer(request: Request) -> LibraryWriter:
    return request.app.state.library_writer


def _get_log_reader(request: Request) -> LogReader:
    return request.app.state.log_reader


def _get_planner(request: Request) -> Planner:
    return request.app.state.planner


def _get_resource_meter(request: Request) -> ResourceMeter:
    return request.app.state.resource_meter


def _get_describe_config(request: Request) -> Callable[[], ConfigStatus]:
    return request.app.state.describe_config


def _get_reload_config(request: Request) -> Callable[[], SettingsChanges]:
    return request.app.state.reload_config


AgentDep = Annotated[Agent, Depends(_get_agent)]
ArtifactRepositoryDep = Annotated[ArtifactRepository, Depends(_get_artifact_repository)]
DescribeConfigDep = Annotated[Callable[[], ConfigStatus], Depends(_get_describe_config)]
ExplainerDep = Annotated[Explainer, Depends(_get_explainer)]
FamilyFinderDep = Annotated[FamilyFinder, Depends(_get_family_finder)]
LibraryWriterDep = Annotated[LibraryWriter, Depends(_get_library_writer)]
LogReaderDep = Annotated[LogReader, Depends(_get_log_reader)]
PlannerDep = Annotated[Planner, Depends(_get_planner)]
ResourceMeterDep = Annotated[ResourceMeter, Depends(_get_resource_meter)]
ReloadConfigDep = Annotated[Callable[[], SettingsChanges], Depends(_get_reload_config)]
