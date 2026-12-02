import time
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock

from app.services.models.scan import ScanRequest
from app.services.models.settings import BatchLimits

MAX_WAITING_CHANGES = 10_000  # more are merged into their folders, e.g. while a long full scan runs


class Inbox:
    """What the loop should scan next, besides full scans. Wakes the loop when something arrives.

    - **Scan requests** (API): repeats merge into one request. Paths add up, a full scan absorbs any paths.
    - **Changes** (watcher): changed paths collect into a batch until `BatchLimits` says it's ready.
    - Thread-safe: the API and watcher threads add, the loop thread takes.
    """

    def __init__(self, limits: BatchLimits, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = Lock()
        self._wake = Event()
        self._clock = clock  # seconds, only differences matter

        # Scan request
        self._paths: set[Path] = set()
        self._full_scan = False

        # Changes
        self._limits = limits
        self._changes: set[Path] = set()
        self._first_change_at = 0.0
        self._last_change_at = 0.0

    def add(self, paths: list[Path] | None) -> ScanRequest:
        """Add a scan request. `None` asks for a full scan. Returns the merged request now waiting."""
        with self._lock:
            if paths is None:
                self._full_scan = True
            else:
                self._paths.update(paths)
            request = self._peek()
        self._wake.set()
        return request

    def take(self) -> ScanRequest | None:
        """Remove and return the waiting scan request, `None` if there isn't one."""
        with self._lock:
            if not self._full_scan and not self._paths:
                return None
            request = self._peek()
            self._paths.clear()
            self._full_scan = False
            return request

    def add_changes(self, paths: list[Path]) -> None:
        """Add changed paths to the batch. Wakes the loop on the first one, so it knows when the batch is due."""
        if not paths:
            return
        with self._lock:
            now = self._clock()
            is_first = not self._changes
            if is_first:
                self._first_change_at = now
            self._last_change_at = now
            self._changes.update(paths)
            if len(self._changes) > MAX_WAITING_CHANGES:
                self._changes = _merge_into_folders(self._changes)
            wake = is_first or len(self._changes) >= self._limits.max_paths
        if wake:
            self._wake.set()

    def take_changes(self) -> list[Path] | None:
        """Remove and return the batch if it's ready, `None` if not."""
        with self._lock:
            if self._seconds_until_ready() != 0:
                return None
            changes = sorted(self._changes)
            self._changes.clear()
            return changes

    def drop_changes(self) -> None:
        """Forget the batch, e.g. when a full scan is about to cover it."""
        with self._lock:
            self._changes.clear()

    def seconds_until_changes(self) -> float | None:
        """Seconds until the batch is ready, 0 if it is, `None` if there are no changes."""
        with self._lock:
            return self._seconds_until_ready()

    def count_changes(self) -> int:
        with self._lock:
            return len(self._changes)

    def use_limits(self, limits: BatchLimits) -> None:
        with self._lock:
            self._limits = limits

    def wait(self, timeout: float) -> None:
        """Sleep until something arrives, `wake()` is called, or `timeout` seconds pass."""
        self._wake.wait(timeout)
        self._wake.clear()

    def wake(self) -> None:
        self._wake.set()

    def _peek(self) -> ScanRequest:
        if self._full_scan:
            return ScanRequest(paths=None)
        return ScanRequest(paths=sorted(self._paths))

    def _seconds_until_ready(self) -> float | None:
        if not self._changes:
            return None
        if len(self._changes) >= self._limits.max_paths:
            return 0
        quiet_end = self._last_change_at + self._limits.quiet.total_seconds()
        max_wait_end = self._first_change_at + self._limits.max_wait.total_seconds()
        return max(0, min(quiet_end, max_wait_end) - self._clock())


def _merge_into_folders(paths: set[Path]) -> set[Path]:
    """Swap paths for their folders, one level up at a time, until few enough are left.

    Scanning a folder covers every path in it, so nothing is lost. Only the scan gets bigger.
    """
    while len(paths) > MAX_WAITING_CHANGES:
        folders = {path.parent for path in paths}
        if folders == paths:  # only drive roots left
            break
        paths = folders
    return paths
