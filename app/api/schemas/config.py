from pathlib import Path

from pydantic import BaseModel, ConfigDict


class ConfigReloadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    changed: list[str]  # names of the changed settings
    added_folders: list[Path]  # scanned next
    removed_folders: list[Path]  # their artifacts become untracked
    restart_required: list[str]  # changed, but only apply after a restart
