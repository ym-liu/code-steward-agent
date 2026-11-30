from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.api.routes import system
from app.core.config import Config, load_config
from app.db.database import open_database

CONFIG_PATH = Path("config.yaml")


def create_app(config: Config | None = None) -> FastAPI:
    if config is None:
        config = load_config(CONFIG_PATH)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        """Open the DB at startup, close it at shutdown."""
        engine = open_database(config.database_path)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="Code Kamaji", lifespan=lifespan)
    app.include_router(system.router)
    return app
