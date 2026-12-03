from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.services.inbox import Inbox
from app.services.models.scan import ScanTrigger
from app.services.schedule import Backoff, FullScanSchedule


@dataclass(frozen=True)
class ScanJob:
    """A scan, saved as a scan run."""

    trigger: ScanTrigger
    paths: list[Path] | None  # None for a full scan

    @property
    def is_full_scan(self) -> bool:
        return self.paths is None


@dataclass(frozen=True)
class BatchJob:
    """Paths the watcher saw change. Only logged, not saved as a scan run."""

    paths: list[Path]


type Job = ScanJob | BatchJob


class JobQueue:
    """Decides what the loop runs next.

    - **Order**: folder scans (new or back), scan requests, watcher batches, then the full scan when it's due.
    - **Due full scan**: drops waiting folders and watcher changes, since it starts after they changed.
    - **Failures**: scheduled full scans and watcher batches retry with a `Backoff`. Requests only report the error.
    - Only the loop thread uses it. `next_full_scan_at` is also read by the status: a stale read is harmless.
    """

    def __init__(self, inbox: Inbox) -> None:
        self._inbox = inbox
        self._schedule = FullScanSchedule()
        self._folder_scans: list[ScanJob] = []  # folders new settings added, or that came back
        self._batch_backoff = Backoff()

    def next(self, interval: timedelta) -> Job | None:
        """`None` if there's nothing to do yet."""
        full_scan_due = self._schedule.is_due(interval)
        if full_scan_due:
            self._folder_scans.clear()
            self._inbox.drop_changes()
        if self._folder_scans:
            return self._folder_scans.pop(0)

        request = self._inbox.take()
        if request is not None:
            return ScanJob(ScanTrigger.MANUAL, request.paths)
        changes = None if self._batch_backoff.is_waiting() else self._inbox.take_changes()
        if changes is not None:
            return BatchJob(changes)
        if full_scan_due:
            return ScanJob(self._schedule.trigger(), None)
        return None

    def seconds_until_next(self, interval: timedelta) -> float:
        """How long the loop can sleep, unless something new arrives."""
        until_full_scan = (self.next_full_scan_at(interval) - datetime.now(UTC)).total_seconds()
        until_changes = self._seconds_until_changes()
        return until_full_scan if until_changes is None else min(until_full_scan, until_changes)

    def next_full_scan_at(self, interval: timedelta) -> datetime:
        return self._schedule.due_at(interval)

    def add_folders(self, folders: list[Path], trigger: ScanTrigger) -> None:
        """Watched folders new settings added, or that came back. Their files fired no events, so they need a scan."""
        if folders:
            self._folder_scans.append(ScanJob(trigger, folders))

    def config_changed(self) -> None:
        """New settings changed what's in scope: only a full scan can catch that."""
        self._schedule.config_changed()

    def done(self, job: Job) -> None:
        match job:
            case BatchJob():
                self._batch_backoff.reset()
            case ScanJob(paths=None):
                self._schedule.done()

    def failed(self, job: Job) -> None:
        match job:
            case BatchJob():
                self._inbox.add_changes(job.paths)
                self._batch_backoff.failed()
            case ScanJob(paths=None) if job.trigger != ScanTrigger.MANUAL:
                self._schedule.failed()

    def redo(self, job: Job) -> None:
        """Queue an interrupted job again. A scheduled full scan is still due, so it needs nothing."""
        match job:
            case BatchJob():
                self._inbox.add_changes(job.paths)
            case ScanJob(trigger=ScanTrigger.MANUAL):
                self._inbox.add(job.paths)
            case ScanJob(paths=list()):
                self._folder_scans.append(job)

    def _seconds_until_changes(self) -> float | None:
        """`None` if there are no changes. A failed batch waits for its retry."""
        until_ready = self._inbox.seconds_until_changes()
        retry_at = self._batch_backoff.retry_at
        if until_ready is None or retry_at is None:
            return until_ready
        return max(until_ready, (retry_at - datetime.now(UTC)).total_seconds(), 0)
