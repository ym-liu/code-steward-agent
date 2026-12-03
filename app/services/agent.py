import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Protocol

from app.integrations.watcher import FolderWatcher
from app.services.errors import AgentStateError, OutOfScopeError
from app.services.inbox import Inbox
from app.services.jobs import BatchJob, Job, JobQueue, ScanJob
from app.services.models.agent import AgentState, AgentStatus
from app.services.models.scan import ReportedChanges, ScanCounts, ScanRequest, ScanRun, ScanStatus
from app.services.models.settings import Settings, SettingsChanges
from app.services.rules.settings import affects_scanning, affects_scope, compare_settings
from app.services.scanner import Scanner

logger = logging.getLogger(__name__)


class Worker(Protocol):
    """Background work that starts and stops with the agent, in its own thread, e.g. the explainer."""

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def join(self) -> None: ...
    def use_settings(self, settings: Settings) -> None: ...


class Agent:
    """The service loop: full scans on a schedule, requested scans, watcher batches, and new settings.

    Runs in its own thread, the only one that writes artifacts and scan runs. Watches the folders while running.
    Starts and stops `workers` with it.
    """

    def __init__(
        self,
        *,
        scanner: Scanner,
        inbox: Inbox,
        watcher: FolderWatcher,
        settings: Settings,
        workers: list[Worker] | None = None,
    ) -> None:
        self._scanner = scanner
        self._workers = workers or []
        self._inbox = inbox
        self._watcher = watcher  # only touched by the loop
        self._jobs = JobQueue(inbox)

        self._lock = Lock()  # guards everything below, read by the API thread
        self._state = AgentState.STOPPED
        self._stop = Event()
        self._interrupt = Event()  # ends the running scan early, on stop or new settings
        self._thread: Thread | None = None
        self._settings = settings
        self._new_settings: Settings | None = None
        self._restart_required: list[str] = []
        self._job: Job | None = None  # running now
        self._watched_folders: list[Path] = []
        self._last_scan: ScanRun | None = None
        self._error: str | None = None

    def start(self) -> None:
        """Raises `AgentStateError` if it isn't stopped."""
        with self._lock:
            self._require("start", AgentState.STOPPED)
            self._state = AgentState.RUNNING
            self._stop.clear()
            self._jobs = JobQueue(self._inbox)  # a fresh schedule: the startup scan is due
            self._thread = Thread(target=self._run, name="agent", daemon=True)
            self._thread.start()
            for worker in self._workers:
                worker.start()

    def stop(self) -> None:
        """Ask the loop to stop after the current step. Raises `AgentStateError` if it isn't running."""
        with self._lock:
            self._require("stop", AgentState.RUNNING)
            self._state = AgentState.STOPPING
            self._stop.set()
            self._interrupt.set()
            for worker in self._workers:
                worker.stop()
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

    def report_changes(self, paths: list[Path]) -> ReportedChanges:
        """Hand `paths` to the inbox as if the watcher saw them change, e.g. to test batches.

        Raises `AgentStateError` if it isn't running.
        """
        with self._lock:
            self._require("report changes", AgentState.RUNNING)
        accepted = [path for path in paths if self._scanner.is_in_scope(path, path.is_dir())]
        self._inbox.add_changes(accepted)
        return ReportedChanges(accepted=accepted, ignored=[path for path in paths if path not in accepted])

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
        for worker in self._workers:
            worker.use_settings(settings)
        self._inbox.wake()
        return replace(changes, restart_required=restart_required)

    def join(self) -> None:
        """Block until the loop and the workers have stopped."""
        if self._thread is not None:
            self._thread.join()

    def status(self) -> AgentStatus:
        with self._lock:
            full_scan_running = isinstance(self._job, ScanJob) and self._job.is_full_scan
            running = self._state == AgentState.RUNNING
            waiting = running and not full_scan_running
            watched = list(self._watched_folders)
            unwatched = [folder for folder in self._settings.watched_folders if folder not in watched]
            return AgentStatus(
                state=self._state,
                last_scan=replace(self._last_scan) if self._last_scan else None,
                next_scan_at=self._next_full_scan_at() if waiting else None,
                error=self._error,
                restart_required=list(self._restart_required),
                watched_folders=watched,
                unwatched_folders=unwatched if running else [],
                waiting_changes=self._inbox.count_changes(),
            )

    def _require(self, action: str, state: AgentState) -> None:
        if self._state != state:
            raise AgentStateError(action, state, self._state)

    def _run(self) -> None:
        logger.info("Agent started")
        try:
            self._loop()
        finally:
            self._watcher.stop()
            for worker in self._workers:
                worker.join()  # so a stopped agent can start again without two copies of a worker
            logger.info("Agent stopped")
            with self._lock:
                self._watched_folders = []
                self._state = AgentState.STOPPED

    def _loop(self) -> None:
        try:
            self._scanner.interrupt_leftover_runs()
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            self._set_error(error)

        self._watch()
        while not self._stop.is_set():
            self._apply_new_settings()
            job = self._jobs.next(self._settings.full_scan_interval)
            if job is None:
                self._inbox.wait(self._jobs.seconds_until_next(self._settings.full_scan_interval))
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
        self._inbox.use_limits(new.watcher_batch)
        if changes.added_folders or changes.removed_folders:
            self._watch()
        try:
            self._scanner.untrack_folders(changes.removed_folders)
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            self._set_error(error)
        if affects_scope(changes):
            self._jobs.config_changed()
        self._jobs.add_folders(changes.added_folders)

    def _run_job(self, job: Job) -> None:
        with self._lock:
            self._job = job
        try:
            match job:
                case ScanJob():
                    self._run_scan(job)
                case BatchJob():
                    self._run_batch(job)
        except Exception as error:  # noqa: BLE001 - keep the loop alive, the error goes into the status
            self._jobs.failed(job)
            self._set_error(error)
        finally:
            with self._lock:
                self._job = None

    def _run_scan(self, job: ScanJob) -> None:
        scan = self._scanner.run_scan(job.trigger, job.paths, self._interrupt)
        _log_scan(scan)
        if scan.status == ScanStatus.INTERRUPTED:
            self._redo(job)
        else:
            self._jobs.done(job)
            if job.is_full_scan:
                self._watch()  # watch folders that are back, e.g. a drive plugged in again
        self._set_last_scan(scan)

    def _run_batch(self, job: BatchJob) -> None:
        started_at = datetime.now(UTC)
        counts = self._scanner.check_changes(job.paths, self._interrupt)
        if counts is None:
            self._redo(job)
            return
        self._jobs.done(job)
        _log_batch(counts, len(job.paths), datetime.now(UTC) - started_at)
        with self._lock:
            self._error = None

    def _redo(self, job: Job) -> None:
        """New settings interrupted the job, so it runs again with them. Not when stopping."""
        if not self._stop.is_set():
            self._jobs.redo(job)

    def _watch(self) -> None:
        watched = self._watcher.watch(self._settings.watched_folders)
        with self._lock:
            self._watched_folders = watched

    def _next_full_scan_at(self) -> datetime:
        return self._jobs.next_full_scan_at(self._settings.full_scan_interval)

    def _set_last_scan(self, scan: ScanRun) -> None:
        with self._lock:
            self._last_scan = scan
            self._error = None

    def _set_error(self, error: Exception) -> None:
        logger.error("Background job failed: %s", error, exc_info=error)
        with self._lock:
            self._error = str(error)


def _log_batch(counts: ScanCounts, paths: int, took: timedelta) -> None:
    """Watcher batches get a log line instead of a saved scan run."""
    logger.info(
        "Watcher batch: %d paths in %.1fs, %d created, %d modified, %d moved, %d deleted, %d skipped",
        paths,
        took.total_seconds(),
        counts.created,
        counts.modified,
        counts.moved,
        counts.deleted,
        counts.skipped,
    )


def _log_scan(scan: ScanRun) -> None:
    took = ((scan.finished_at or scan.started_at) - scan.started_at).total_seconds()
    logger.info(
        "Scan %s (%s) in %.1fs: %d created, %d modified, %d moved, %d deleted, %d skipped",
        scan.status,
        scan.trigger,
        took,
        scan.created,
        scan.modified,
        scan.moved,
        scan.deleted,
        scan.skipped,
    )
