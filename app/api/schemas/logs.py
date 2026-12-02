from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.services.models.log import LogLevel


class LogEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    time: datetime
    level: LogLevel
    logger: str
    message: str
    error: str | None


class LogListResponse(BaseModel):
    items: list[LogEntryResponse]  # newest first
