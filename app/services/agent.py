from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Lock, Thread

from app.services.errors import AgentStateError, OutOfScopeError
from app.services.inbox import Inbox
from app.services.models.agent import AgentState, AgentStatus
from app.services.models.scan import ScanRequest, ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.scanner import Scanner

FIRST_RETRY = timedelta(minutes=1)
MAX_RETRY = timedelta(hours=1)


class Agent:
    """The service loop: a full scan at start, then every `full_scan_interval`, plus requested scans.

    Runs in its own thread.
    """

    def __init__(
        self, *, scanner: Scanner, scan_runs: ScanRunRepository, inbox: Inbox, full_scan_interval: timedelta
    ) -> None:
        self._scanner = scanner
        self._scan_runs = scan_runs
        self._inbox = inbox
        self._full_scan_interval = full_scan_interval

        self._lock = Lock()  # guards everything below, read by the API thread
        self._state = AgentState.STOPPED
        self._stop = Event()
        self._thread: Thread | None = None
        self._last_scan: ScanRun | None = None
        self._next_scan_at: datetime | None = None
        self._error: str | None = None

    def start(self) -> None:
        """Raises `AgentStateError` if it isn't stopped."""
        with self._lock:
            self._require("start", AgentState.STOPPED)
            self._state = AgentState.RUNNING
            self._stop.clear()
            self._thread = Thread(target=self._run, name="agent", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Ask the loop to stop after the current step. Raises `AgentStateError` if it isn't running."""
        with self._lock:
            self._require("stop", AgentState.RUNNING)
            self._state = AgentState.STOPPING
            self._stop.set()
            self._inbox.wake()

    def request_scan(self, paths: list[Path] | None) -> ScanRequest:
        """Queue a scan of `paths`, or a full scan if `None`. Returns the merged request now waiting.

        Raises `AgentStateError` if it isn't running, `OutOfScopeError` if any path is out of scope.
        """
        with self._lock:
            self._require("scan", AgentState.RUNNING)
        outside = self._scanner.find_out_of_scope(paths) if paths else []
        if outside:
            raise OutOfScopeError(outside)
        return self._inbox.add(paths)

    def join(self) -> None:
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

    def _require(self, action: str, state: AgentState) -> None:
        if self._state != state:
            raise AgentStateError(action, state, self._state)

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
        next_full_scan_at = datetime.now(UTC)

        while not self._stop.is_set():
            request = self._inbox.take()
            if request is None and datetime.now(UTC) < next_full_scan_at:
                self._inbox.wait((next_full_scan_at - datetime.now(UTC)).total_seconds())
                continue

            paths = request.paths if request else None
            try:
                self._interrupt_leftover_runs()
                scan = self._scanner.run_scan(ScanTrigger.MANUAL if request else trigger, paths, self._stop)
            except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
                # Scheduled scans retry with growing pauses, requested ones only report the error
                if request is None:
                    next_full_scan_at = datetime.now(UTC) + retry
                    retry = _next_retry(retry)
                self._update(error=str(error), next_scan_at=next_full_scan_at)
                continue

            # A full scan, requested or not, restarts the schedule
            if paths is None:
                next_full_scan_at = datetime.now(UTC) + self._full_scan_interval
                trigger = ScanTrigger.SCHEDULED
                retry = FIRST_RETRY
            self._update(last_scan=scan, error=None, next_scan_at=next_full_scan_at)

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
