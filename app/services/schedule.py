from datetime import UTC, datetime, timedelta

from app.services.models.scan import ScanTrigger

FIRST_RETRY = timedelta(minutes=1)
MAX_RETRY = timedelta(hours=1)


class Backoff:
    """Growing pauses before retrying something that failed: 1 minute, doubling up to 1 hour."""

    def __init__(self) -> None:
        self.retry_at: datetime | None = None  # None if nothing failed
        self._pause = FIRST_RETRY

    def is_waiting(self) -> bool:
        return self.retry_at is not None and self.retry_at > datetime.now(UTC)

    def failed(self) -> None:
        self.retry_at = datetime.now(UTC) + self._pause
        self._pause = min(self._pause * 2, MAX_RETRY)

    def reset(self) -> None:
        self.retry_at = None
        self._pause = FIRST_RETRY


class FullScanSchedule:
    """When the next full scan is due, and why.

    - Due right away at startup, and after a config change that only a full scan can catch.
    - Then every `interval` after the last full scan that worked.
    - A failed one retries with a `Backoff`.
    """

    def __init__(self) -> None:
        self._last_done_at: datetime | None = None  # None: none worked yet, so the startup scan is due
        self._config_changed = False
        self._backoff = Backoff()

    def due_at(self, interval: timedelta) -> datetime:
        if self._backoff.retry_at is not None:
            return self._backoff.retry_at
        if self._last_done_at is None or self._config_changed:
            return datetime.now(UTC)
        return self._last_done_at + interval

    def is_due(self, interval: timedelta) -> bool:
        return self.due_at(interval) <= datetime.now(UTC)

    def trigger(self) -> ScanTrigger:
        if self._last_done_at is None:
            return ScanTrigger.STARTUP
        if self._config_changed:
            return ScanTrigger.CONFIG_CHANGED
        return ScanTrigger.SCHEDULED

    def config_changed(self) -> None:
        self._config_changed = True

    def done(self) -> None:
        """A full scan worked, requested or not, so the next one is a full interval away."""
        self._last_done_at = datetime.now(UTC)
        self._config_changed = False
        self._backoff.reset()

    def failed(self) -> None:
        self._backoff.failed()
