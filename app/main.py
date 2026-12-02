from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.errors import add_error_handlers
from app.api.routes import artifacts, scans, system
from app.core.config import Config, load_config
from app.core.priority import lower_priority
from app.db.database import open_database
from app.services.agent import Agent
from app.services.errors import AgentStateError
from app.services.inbox import Inbox
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.scanner import Scanner

CONFIG_PATH = Path("config.yaml")


def create_app(config: Config | None = None) -> FastAPI:
    if config is None:
        config = load_config(CONFIG_PATH)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        """Lower the priority, open the DB and start the agent at startup. Stop both at shutdown."""
        lower_priority()
        engine = open_database(config.database_path)
        app.state.artifact_repository = ArtifactRepository(engine)
        agent = _build_agent(config, engine, app.state.artifact_repository)
        app.state.agent = agent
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
    app.include_router(scans.router)
    app.include_router(system.router)
    return app


def _build_agent(config: Config, engine: Engine, artifacts: ArtifactRepository) -> Agent:
    scan_runs = ScanRunRepository(engine)
    scanner = Scanner(
        artifacts=artifacts,
        scan_runs=scan_runs,
        watched_folders=config.watched_folders,
        deny_paths=config.deny_paths,
        ignore=config.ignore,
        max_file_size=config.max_file_size_mb * 1024 * 1024,
    )
    return Agent(
        scanner=scanner,
        scan_runs=scan_runs,
        inbox=Inbox(),
        full_scan_interval=timedelta(days=config.full_scan_interval_days),
    )
