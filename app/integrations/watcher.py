import logging
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    EventsLostEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEvent,
    FileSystemEventHandler,
)
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver, ObservedWatch
from watchdog.observers.polling import PollingObserver

logger = logging.getLogger(__name__)

# Folder "modified" events are left out: they only say something inside changed, which fires its own event
EVENTS: list[type[FileSystemEvent]] = [
    FileCreatedEvent,
    FileModifiedEvent,
    FileDeletedEvent,
    FileMovedEvent,
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    EventsLostEvent,
]


@dataclass(frozen=True)
class _Watch:
    observed: ObservedWatch
    folder_id: int  # changes if the folder is deleted and made again, e.g. a drive plugged back in
    polled: bool


class FolderWatcher:
    """Reports changed paths under some folders, from OS file events, or by polling drives that send none.

    - `keep(path, is_folder)` filters the paths, like `walk_files`.
    - `on_change(paths)` gets the kept paths, on watchdog's thread. A move reports both paths.
    - When the OS drops events (its buffer is full), the whole watched folder is reported.
    - A folder that went away stops reporting. `watch` again to pick it up once it's back.
    - Polled folders are compared with their last look every `poll_seconds`, which stats every file in them.
    - Not thread-safe: call `watch` and `stop` from one thread.
    """

    def __init__(
        self,
        *,
        keep: Callable[[Path, bool], bool],
        on_change: Callable[[list[Path]], None],
        poll_seconds: float = 300,
    ) -> None:
        self._handler = _Handler(keep, on_change)
        self._poll_seconds = poll_seconds
        self._observers: dict[bool, BaseObserver] = {}  # by `polled`
        self._watches: dict[Path, _Watch] = {}

    def watch(self, folders: list[Path], polled: list[Path] | None = None) -> list[Path]:
        """Watch exactly `folders`, polling those in `polled`. Returns the ones watched now.

        Missing or unreadable folders are logged and skipped.
        """
        if not self._observers:
            self._observers = {False: Observer(), True: PollingObserver(timeout=self._poll_seconds)}
            for observer in self._observers.values():
                observer.start()

        for folder in [folder for folder in self._watches if folder not in folders]:
            self._unschedule(folder)

        for folder in folders:
            is_polled = folder in (polled or [])
            folder_id = _find_folder_id(folder)
            watch = self._watches.get(folder)
            if watch is not None and (watch.folder_id, watch.polled) == (folder_id, is_polled):
                continue

            # Check: The old watch is dead, since the folder is gone or was made again, or it's polled now or no more
            if watch is not None:
                self._unschedule(folder)

            # Check: The folder is there. Windows would only fail later, on watchdog's thread
            if folder_id is None:
                logger.warning("Can't watch %s: missing, or not a folder", folder)
                continue

            try:
                observer = self._observers[is_polled]
                observed = observer.schedule(self._handler, folder, recursive=True, event_filter=EVENTS)
            except OSError as error:
                logger.warning("Can't watch %s: %s", folder, error)
                continue
            self._watches[folder] = _Watch(observed, folder_id, is_polled)
        return [folder for folder in folders if folder in self._watches]

    def stop(self) -> None:
        """Stop watching every folder. `watch` starts again."""
        for observer in self._observers.values():
            observer.stop()
        for observer in self._observers.values():
            observer.join()
        self._observers = {}
        self._watches.clear()

    def _unschedule(self, folder: Path) -> None:
        watch = self._watches.pop(folder)
        self._observers[watch.polled].unschedule(watch.observed)


def _find_folder_id(folder: Path) -> int | None:
    """The folder's file ID (inode), `None` if it's missing or not a folder."""
    try:
        info = folder.stat()
    except OSError:
        return None
    return info.st_ino if stat.S_ISDIR(info.st_mode) else None


class _Handler(FileSystemEventHandler):
    def __init__(self, keep: Callable[[Path, bool], bool], on_change: Callable[[list[Path]], None]) -> None:
        self._keep = keep
        self._on_change = on_change

    def on_any_event(self, event: FileSystemEvent) -> None:
        # Check: Events lost, so anything in the watched folder may have changed
        if isinstance(event, EventsLostEvent):
            logger.warning("File events lost in %s, it will be scanned again", os.fsdecode(event.src_path))
            self._on_change([Path(os.fsdecode(event.src_path))])
            return

        paths = [Path(os.fsdecode(path)) for path in (event.src_path, event.dest_path) if path]
        kept = [path for path in paths if self._keep(path, event.is_directory)]
        if kept:
            self._on_change(kept)
