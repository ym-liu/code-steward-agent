from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.errors import add_error_handlers
from app.api.routes import artifacts, config, scans, system
from app.core.config import Config, load_config
from app.core.priority import lower_priority
from app.db.database import open_database
from app.integrations.watcher import FolderWatcher
from app.services.agent import Agent
from app.services.errors import AgentStateError, InvalidConfigError
from app.services.inbox import Inbox
from app.services.models.settings import BatchLimits, Settings, SettingsChanges
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.scanner import Scanner

CONFIG_PATH = Path("config.yaml")


def create_app(config_path: Path = CONFIG_PATH) -> FastAPI:
    startup_config = load_config(config_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        """Lower the priority, open the DB and start the agent at startup. Stop both at shutdown."""
        lower_priority()
        engine = open_database(startup_config.database_path)
        app.state.artifact_repository = ArtifactRepository(engine)
        agent = _build_agent(startup_config, engine, app.state.artifact_repository)
        app.state.agent = agent
        app.state.reload_config = partial(_reload_config, config_path, startup_config, agent)
        agent.start()
        try:
            yield
        finally:
            with suppress(AgentStateError):  # already stopped through the API
                agent.stop()
            agent.join()
            engine.dispose()

    app = FastAPI(title="Code Kamaji", lifespan=lifespan)
    add_error_handlers(app)
    app.include_router(artifacts.router)
    app.include_router(config.router)
    app.include_router(scans.router)
    app.include_router(system.router)
    return app


def _build_agent(config: Config, engine: Engine, artifacts: ArtifactRepository) -> Agent:
    settings = _to_settings(config)
    scanner = Scanner(artifacts=artifacts, scan_runs=ScanRunRepository(engine), settings=settings)
    inbox = Inbox(settings.watcher_batch)
    watcher = FolderWatcher(keep=scanner.is_in_scope, on_change=inbox.add_changes)
    return Agent(scanner=scanner, inbox=inbox, watcher=watcher, settings=settings)


def _reload_config(path: Path, startup_config: Config, agent: Agent) -> SettingsChanges:
    """Re-read config.yaml and hand the agent the new settings. The DB only changes on a restart."""
    try:
        new_config = load_config(path)
    except (OSError, ValueError) as error:
        raise InvalidConfigError(str(error)) from error
    restart_required = ["database_path"] if new_config.database_path != startup_config.database_path else []
    return agent.update_settings(_to_settings(new_config), restart_required=restart_required)


def _to_settings(config: Config) -> Settings:
    return Settings(
        watched_folders=config.watched_folders,
        deny_paths=config.deny_paths,
        ignore=config.ignore,
        max_file_size=config.max_file_size_mb * 1024 * 1024,
        full_scan_interval=timedelta(days=config.full_scan_interval_days),
        watcher_batch=BatchLimits(
            max_paths=config.watcher_batch.max_paths,
            quiet=timedelta(seconds=config.watcher_batch.quiet_seconds),
            max_wait=timedelta(seconds=config.watcher_batch.max_wait_seconds),
        ),
    )
