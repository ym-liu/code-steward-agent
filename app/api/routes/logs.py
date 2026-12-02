from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.api.deps import LogReaderDep
from app.api.schemas.logs import LogEntryResponse, LogListResponse
from app.services.models.log import LogLevel

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("")
def list_logs(
    logs: LogReaderDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    level: Annotated[LogLevel | None, Query(description="This level and above")] = None,
    search: Annotated[str | None, Query(description="Text in the message, any case")] = None,
    since: Annotated[AwareDatetime | None, Query(description="Only newer entries, e.g. 2026-12-02T14:00:00Z")] = None,
) -> LogListResponse:
    entries = logs.list_entries(limit=limit, level=level, search=search, since=since)
    return LogListResponse(items=[LogEntryResponse.model_validate(entry) for entry in entries])
