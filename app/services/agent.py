from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event, Lock, Thread

from app.services.models.agent import AgentState, AgentStatus
from app.services.models.scan import ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.scanner import Scanner

FIRST_RETRY = timedelta(minutes=1)
MAX_RETRY = timedelta(hours=1)


class Agent:
    """The service loop: a full scan at start, then every `full_scan_interval`. Runs in its own thread."""

    def __init__(self, *, scanner: Scanner, scan_runs: ScanRunRepository, full_scan_interval: timedelta) -> None:
        self._scanner = scanner
        self._scan_runs = scan_runs
        self._full_scan_interval = full_scan_interval

        self._lock = Lock()  # guards everything below, read by the API thread
        self._state = AgentState.STOPPED
        self._stop = Event()
        self._thread: Thread | None = None
        self._last_scan: ScanRun | None = None
        self._next_scan_at: datetime | None = None
        self._error: str | None = None

    def start(self) -> bool:
        """`False` if it isn't stopped."""
        with self._lock:
            if self._state != AgentState.STOPPED:
                return False
            self._state = AgentState.RUNNING
            self._stop.clear()
            self._thread = Thread(target=self._run, name="agent", daemon=True)
            self._thread.start()
            return True

    def stop(self) -> bool:
        """Ask the loop to stop after the current step. `False` if it isn't running."""
        with self._lock:
            if self._state != AgentState.RUNNING:
                return False
            self._state = AgentState.STOPPING
            self._stop.set()
            return True

    def wait(self) -> None:
        """Block until the loop has stopped."""
        if self._thread is not None:
            self._thread.join()

    def status(self) -> AgentStatus:
        with self._lock:
            return AgentStatus(
                state=self._state,
                last_scan=replace(self._last_scan) if self._last_scan else None,
                next_scan_at=self._next_scan_at,
                error=self._error,
            )

    def _run(self) -> None:
        try:
            self._loop()
        finally:
            with self._lock:
                self._state = AgentState.STOPPED
                self._next_scan_at = None

    def _loop(self) -> None:
        trigger = ScanTrigger.STARTUP
        retry = FIRST_RETRY

        while not self._stop.is_set():
            try:
                self._interrupt_leftover_runs()
                scan = self._scanner.run_full_scan(trigger, self._stop)
            except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
                pause = retry
                retry = _next_retry(retry)
                self._update(error=str(error), next_scan_at=_now() + pause)
            else:
                pause = self._full_scan_interval
                retry = FIRST_RETRY
                trigger = ScanTrigger.SCHEDULED
                self._update(last_scan=scan, error=None, next_scan_at=_now() + pause)

            self._stop.wait(pause.total_seconds())

    def _interrupt_leftover_runs(self) -> None:
        """Runs still marked running were cut off by a crash, since only one scan runs at a time."""
        for scan in self._scan_runs.list_with_status(ScanStatus.RUNNING):
            scan.status = ScanStatus.INTERRUPTED
            self._scan_runs.save(scan)

    def _update(self, *, error: str | None, next_scan_at: datetime, last_scan: ScanRun | None = None) -> None:
        with self._lock:
            if last_scan is not None:
                self._last_scan = last_scan
            self._error = error
            self._next_scan_at = next_scan_at


def _next_retry(retry: timedelta) -> timedelta:
    """Double the pause after each failure, up to `MAX_RETRY`."""
    return min(retry * 2, MAX_RETRY)


def _now() -> datetime:
    return datetime.now(UTC)
