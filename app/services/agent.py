from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Lock, Thread

from app.services.errors import AgentStateError, OutOfScopeError
from app.services.inbox import Inbox
from app.services.models.agent import AgentState, AgentStatus
from app.services.models.scan import ScanRequest, ScanRun, ScanStatus, ScanTrigger
from app.services.models.settings import Settings, SettingsChanges
from app.services.rules.settings import affects_scanning, affects_scope, compare_settings
from app.services.scanner import Scanner
from app.services.schedule import FullScanSchedule


@dataclass(frozen=True)
class _Job:
    """A scan for the loop to run."""

    trigger: ScanTrigger
    paths: list[Path] | None  # None for a full scan


class Agent:
    """The service loop: full scans on a schedule, requested scans, and new settings.

    Runs in its own thread, the only one that writes to the DB.
    """

    def __init__(self, *, scanner: Scanner, inbox: Inbox, settings: Settings) -> None:
        self._scanner = scanner
        self._inbox = inbox
        self._folders_to_scan: list[Path] = []  # added by new settings, only touched by the loop
        self._schedule = FullScanSchedule()  # changed by the loop, read by status(): a stale read is harmless

        self._lock = Lock()  # guards everything below, read by the API thread
        self._state = AgentState.STOPPED
        self._stop = Event()
        self._interrupt = Event()  # ends the running scan early, on stop or new settings
        self._thread: Thread | None = None
        self._settings = settings
        self._new_settings: Settings | None = None
        self._restart_required: list[str] = []
        self._job: _Job | None = None  # running now
        self._last_scan: ScanRun | None = None
        self._error: str | None = None

    def start(self) -> None:
        """Raises `AgentStateError` if it isn't stopped."""
        with self._lock:
            self._require("start", AgentState.STOPPED)
            self._state = AgentState.RUNNING
            self._stop.clear()
            self._schedule = FullScanSchedule()
            self._thread = Thread(target=self._run, name="agent", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Ask the loop to stop after the current step. Raises `AgentStateError` if it isn't running."""
        with self._lock:
            self._require("stop", AgentState.RUNNING)
            self._state = AgentState.STOPPING
            self._stop.set()
            self._interrupt.set()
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

    def update_settings(self, settings: Settings, *, restart_required: list[str]) -> SettingsChanges:
        """Switch to new settings before the next scan. A running scan they affect is interrupted and redone.

        While stopped, they apply at the next start. `restart_required` shows in the status until a restart.
        """
        with self._lock:
            changes = compare_settings(self._new_settings or self._settings, settings)
            self._new_settings = settings
            self._restart_required = restart_required
            if affects_scanning(changes):
                self._interrupt.set()
        self._inbox.wake()
        return replace(changes, restart_required=restart_required)

    def join(self) -> None:
        """Block until the loop has stopped."""
        if self._thread is not None:
            self._thread.join()

    def status(self) -> AgentStatus:
        with self._lock:
            full_scan_running = self._job is not None and self._job.paths is None
            waiting = self._state == AgentState.RUNNING and not full_scan_running
            return AgentStatus(
                state=self._state,
                last_scan=replace(self._last_scan) if self._last_scan else None,
                next_scan_at=self._next_full_scan_at() if waiting else None,
                error=self._error,
                restart_required=list(self._restart_required),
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

    def _loop(self) -> None:
        try:
            self._scanner.interrupt_leftover_runs()
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            self._set_error(error)

        while not self._stop.is_set():
            self._apply_new_settings()
            job = self._next_job()
            if job is None:
                self._inbox.wait((self._next_full_scan_at() - datetime.now(UTC)).total_seconds())
                continue
            self._run_job(job)

    def _apply_new_settings(self) -> None:
        with self._lock:
            old, new = self._settings, self._new_settings
            self._settings = new or old
            self._new_settings = None
            self._interrupt.clear()
            if self._stop.is_set():
                self._interrupt.set()
        if new is None:
            return

        changes = compare_settings(old, new)
        self._scanner.use_settings(new)
        try:
            self._scanner.untrack_folders(changes.removed_folders)
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            self._set_error(error)
        if affects_scope(changes):
            self._schedule.config_changed()
        self._folders_to_scan += changes.added_folders

    def _next_job(self) -> _Job | None:
        """Folders new settings added, then requests, then the full scan when it's due. `None` if nothing to do."""
        full_scan_due = self._schedule.is_due(self._settings.full_scan_interval)
        if full_scan_due:
            self._folders_to_scan.clear()  # the full scan covers them
        if self._folders_to_scan:
            folders, self._folders_to_scan = self._folders_to_scan, []
            return _Job(ScanTrigger.CONFIG_CHANGED, folders)

        request = self._inbox.take()
        if request is not None:
            return _Job(ScanTrigger.MANUAL, request.paths)
        if full_scan_due:
            return _Job(self._schedule.trigger(), None)
        return None

    def _run_job(self, job: _Job) -> None:
        with self._lock:
            self._job = job
        try:
            scan = self._scanner.run_scan(job.trigger, job.paths, self._interrupt)
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            # Scheduled full scans retry with growing pauses, the others only report the error
            if job.paths is None and job.trigger != ScanTrigger.MANUAL:
                self._schedule.failed()
            self._set_error(error)
            return
        finally:
            with self._lock:
                self._job = None

        if scan.status == ScanStatus.INTERRUPTED:
            self._redo(job)
        elif job.paths is None:
            self._schedule.done()
        self._set_last_scan(scan)

    def _redo(self, job: _Job) -> None:
        """Queue a scan new settings interrupted again. A scheduled full scan is still due, so it needs nothing."""
        if self._stop.is_set():
            return
        if job.trigger == ScanTrigger.MANUAL:
            self._inbox.add(job.paths)
        elif job.paths is not None:
            self._folders_to_scan += job.paths

    def _next_full_scan_at(self) -> datetime:
        return self._schedule.due_at(self._settings.full_scan_interval)

    def _set_last_scan(self, scan: ScanRun) -> None:
        with self._lock:
            self._last_scan = scan
            self._error = None

    def _set_error(self, error: Exception) -> None:
        with self._lock:
            self._error = str(error)
