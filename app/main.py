import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.errors import add_error_handlers
from app.api.routes import artifacts, config, events, library, logs, scans, system
from app.core.config import RESTART_SETTINGS, Config, ConfigFile, find_changed_settings, load_config
from app.core.priority import lower_priority
from app.db.database import open_database
from app.integrations.ai.ollama import OllamaClient
from app.integrations.log_file import HideHomeFolder, open_log_file
from app.integrations.system import SystemMonitor
from app.integrations.watcher import FolderWatcher
from app.services.agent import Agent, Worker
from app.services.errors import AgentStateError, InvalidConfigError
from app.services.explainer import Explainer
from app.services.families import FamilyFinder
from app.services.inbox import Inbox
from app.services.library_writer import LibraryWriter
from app.services.logs import LogReader
from app.services.models.settings import AISettings, BatchLimits, ConfigStatus, Settings, SettingsChanges, Topic
from app.services.planner import Planner
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.explanations import ExplanationRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.resources import ResourceMeter
from app.services.scanner import Scanner

CONFIG_PATH = Path("config.yaml")

logger = logging.getLogger(__name__)


def create_app(config_path: Path = CONFIG_PATH) -> FastAPI:
    config_file = ConfigFile(config_path)
    startup_config = config_file.startup

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        """Start logging, lower the priority, open the DB and start the agent. Stop them all at shutdown."""
        log_handlers = _start_logging(startup_config)
        lower_priority()
        engine = open_database(startup_config.database_path)
        app.state.artifact_repository = ArtifactRepository(engine)
        app.state.family_finder = FamilyFinder(app.state.artifact_repository)
        app.state.log_reader = LogReader(startup_config.log_path)
        settings = _to_settings(startup_config)
        explanations = ExplanationRepository(engine)
        app.state.planner = Planner(app.state.artifact_repository, explanations, settings)
        app.state.library_writer = LibraryWriter(explanations, settings)
        monitor = SystemMonitor()
        app.state.resource_meter = ResourceMeter(monitor, startup_config.database_path, startup_config.log_path)
        app.state.explainer = Explainer(
            explanations=explanations,
            connect=OllamaClient,
            monitor=monitor,
            settings=settings,
        )
        workers = [app.state.explainer]
        agent = _build_agent(settings, startup_config.poll_seconds, engine, app.state.artifact_repository, workers)
        app.state.agent = agent
        library_services = [app.state.planner, app.state.library_writer]
        app.state.reload_config = partial(_reload_config, config_file, agent, library_services)
        app.state.describe_config = partial(_describe_config, config_file)
        agent.start()
        try:
            yield
        finally:
            with suppress(AgentStateError):  # already stopped through the API
                agent.stop()
            app.state.library_writer.stop()
            agent.join()
            app.state.library_writer.join()
            engine.dispose()
            _stop_logging(log_handlers)

    app = FastAPI(title="Code Kamaji", lifespan=lifespan)
    add_error_handlers(app)
    app.include_router(artifacts.router)
    app.include_router(config.router)
    if startup_config.allow_fake_events:
        app.include_router(events.router)
    app.include_router(library.router)
    app.include_router(logs.router)
    app.include_router(scans.router)
    app.include_router(system.router)
    return app


def _build_agent(
    settings: Settings, poll_seconds: int, engine: Engine, artifacts: ArtifactRepository, workers: list[Worker]
) -> Agent:
    scanner = Scanner(artifacts=artifacts, scan_runs=ScanRunRepository(engine), settings=settings)
    inbox = Inbox(settings.watcher_batch)
    watcher = FolderWatcher(keep=scanner.is_in_scope, on_change=inbox.add_changes, poll_seconds=poll_seconds)
    return Agent(scanner=scanner, inbox=inbox, watcher=watcher, settings=settings, workers=workers)


def _reload_config(
    config_file: ConfigFile, agent: Agent, library_services: list[Planner | LibraryWriter]
) -> SettingsChanges:
    """Re-read config.yaml and hand the services the new settings. The DB only changes on a restart."""
    try:
        new_config = config_file.reload()
    except (OSError, ValueError) as error:
        raise InvalidConfigError(str(error)) from error
    restart_required = config_file.restart_required()
    settings = _to_settings(new_config)
    changes = agent.update_settings(settings, restart_required=restart_required)
    for service in library_services:
        service.use_settings(settings)
    logger.info("Config reloaded, changed: %s", ", ".join(changes.changed + restart_required) or "nothing")
    return changes


def _describe_config(config_file: ConfigFile) -> ConfigStatus:
    running = config_file.running
    try:
        edited = find_changed_settings(running, load_config(config_file.path))
        file_error = None
    except (OSError, ValueError) as error:
        edited, file_error = [], str(error)
    return ConfigStatus(
        config=running.model_dump(mode="json"),
        reload_needed=[name for name in edited if name not in RESTART_SETTINGS],
        restart_needed=[name for name in edited if name in RESTART_SETTINGS],
        file_error=file_error,
    )


def _to_settings(config: Config) -> Settings:
    return Settings(
        watched_folders=config.watched_folders,
        deny_paths=[*config.deny_paths, config.library_path],
        poll_folders=config.poll_folders,
        ignore=config.ignore,
        max_file_size=config.max_file_size_mb * 1024 * 1024,
        full_scan_interval=timedelta(days=config.full_scan_interval_days),
        watcher_batch=BatchLimits(
            max_paths=config.watcher_batch.max_paths,
            quiet=timedelta(seconds=config.watcher_batch.quiet_seconds),
            max_wait=timedelta(seconds=config.watcher_batch.max_wait_seconds),
        ),
        library_path=config.library_path,
        topics=[Topic(id=topic.id, description=topic.description, hints=topic.hints) for topic in config.topics],
        ai=_to_ai_settings(config) if config.ai.enabled else None,
    )


def _to_ai_settings(config: Config) -> AISettings:
    return AISettings(
        url=config.ai.url,
        model=config.ai.model,
        max_cpu_percent=config.ai.max_cpu_percent,
        pause_on_battery=config.ai.pause_on_battery,
    )


def _start_logging(config: Config) -> list[logging.Handler]:
    """Plain text on the console, JSON Lines in the log file. Only Code Kamaji's own loggers (`app.*`)."""
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handlers = [console, open_log_file(config.log_path)]

    app_logger = logging.getLogger("app")
    app_logger.setLevel(config.log_level)
    app_logger.propagate = False  # uvicorn logs to the console on its own
    for handler in handlers:
        handler.addFilter(HideHomeFolder())
        app_logger.addHandler(handler)
    return handlers


def _stop_logging(handlers: list[logging.Handler]) -> None:
    for handler in handlers:
        logging.getLogger("app").removeHandler(handler)
        handler.close()
