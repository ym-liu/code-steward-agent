from fastapi import APIRouter

from app.api.deps import ReloadConfigDep
from app.api.schemas.config import ConfigReloadResponse

router = APIRouter(prefix="/config", tags=["config"])


@router.post("/reload", responses={422: {"description": "config.yaml is missing or invalid"}})
def reload_config(reload: ReloadConfigDep) -> ConfigReloadResponse:
    """Re-read config.yaml and apply it without a restart. An invalid file changes nothing.

    A running scan the change affects is interrupted and redone with the new settings.
    """
    return ConfigReloadResponse.model_validate(reload())
