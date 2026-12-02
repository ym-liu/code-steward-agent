from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.paths import FullPath


class ReportChangesRequest(BaseModel):
    paths: list[FullPath] = Field(min_length=1)


class ReportedChangesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    accepted: list[Path]  # waiting for a batch
    ignored: list[Path]  # out of scope
