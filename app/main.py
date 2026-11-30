from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.routes import system
from app.core.config import Config, load_config
from app.core.priority import lower_priority
from app.db.database import open_database
from app.services.agent import Agent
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
        agent = _build_agent(config, engine)
        app.state.agent = agent
        agent.start()
        try:
            yield
        finally:
            agent.stop()
            agent.wait()
            engine.dispose()

    app = FastAPI(title="Code Kamaji", lifespan=lifespan)
    app.include_router(system.router)
    return app


def _build_agent(config: Config, engine: Engine) -> Agent:
    scan_runs = ScanRunRepository(engine)
    scanner = Scanner(
        artifacts=ArtifactRepository(engine),
        scan_runs=scan_runs,
        watched_folders=config.watched_folders,
        deny_paths=config.deny_paths,
        ignore=config.ignore,
        max_file_size=config.max_file_size_mb * 1024 * 1024,
    )
    return Agent(
        scanner=scanner,
        scan_runs=scan_runs,
        full_scan_interval=timedelta(days=config.full_scan_interval_days),
    )
