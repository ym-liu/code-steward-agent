from fastapi import APIRouter

from app.api.deps import DescribeConfigDep, ReloadConfigDep
from app.api.schemas.config import ConfigReloadResponse, ConfigResponse

router = APIRouter(prefix="/config", tags=["config"])


@router.get("")
def get_config(describe: DescribeConfigDep) -> ConfigResponse:
    """The config in use, and which settings in config.yaml are waiting for a reload or a restart."""
    return ConfigResponse.model_validate(describe())


@router.post("/reload", responses={422: {"description": "config.yaml is missing or invalid"}})
def reload_config(reload: ReloadConfigDep) -> ConfigReloadResponse:
    """Re-read config.yaml and apply it without a restart. An invalid file changes nothing.

    A running scan the change affects is interrupted and redone with the new settings.
    """
    return ConfigReloadResponse.model_validate(reload())
