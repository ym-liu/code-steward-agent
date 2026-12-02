from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


LEVEL_ORDER = list(LogLevel)


@dataclass(frozen=True, kw_only=True)
class LogEntry:
    time: datetime
    level: LogLevel
    logger: str  # module that wrote it, e.g. app.services.agent
    message: str
    error: str | None = None  # traceback, for errors
