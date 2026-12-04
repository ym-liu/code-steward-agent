from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict


class ConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    config: dict[str, Any]  # as in config.yaml, with defaults filled in and ~ expanded
    reload_needed: list[str]  # settings edited in config.yaml since the last reload
    restart_needed: list[str]  # settings edited that only apply after a restart
    file_error: str | None  # config.yaml is missing or invalid now, a reload would fail


class ConfigReloadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    changed: list[str]  # names of the changed settings
    added_folders: list[Path]  # scanned next
    removed_folders: list[Path]  # their artifacts become untracked
    restart_required: list[str]  # changed, but only apply after a restart
