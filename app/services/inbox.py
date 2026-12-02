from pathlib import Path
from threading import Event, Lock

from app.services.models.scan import ScanRequest


class Inbox:
    """Holds the next scan request, and wakes the loop when one arrives.

    - Repeats merge into one request: paths add up, a full scan absorbs any paths.
    - Thread-safe: the API thread adds, the loop thread takes.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._wake = Event()
        self._paths: set[Path] = set()
        self._full_scan = False

    def add(self, paths: list[Path] | None) -> ScanRequest:
        """Add a request. `None` asks for a full scan. Returns the merged request now waiting."""
        with self._lock:
            if paths is None:
                self._full_scan = True
            else:
                self._paths.update(paths)
            request = self._peek()
        self._wake.set()
        return request

    def take(self) -> ScanRequest | None:
        """Remove and return the waiting request, `None` if there isn't one."""
        with self._lock:
            if not self._full_scan and not self._paths:
                return None
            request = self._peek()
            self._paths.clear()
            self._full_scan = False
            return request

    def wait(self, timeout: float) -> None:
        """Sleep until a request arrives, `wake()` is called, or `timeout` seconds pass."""
        self._wake.wait(timeout)
        self._wake.clear()

    def wake(self) -> None:
        self._wake.set()

    def _peek(self) -> ScanRequest:
        if self._full_scan:
            return ScanRequest(paths=None)
        return ScanRequest(paths=sorted(self._paths))
