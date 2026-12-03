import time
from threading import Lock

import pytest
from watchdog.events import EventsLostEvent, FileCreatedEvent

from app.integrations.watcher import FolderWatcher, _Handler
from tests.waiting import wait_until


class Recorder:
    """Collects the reported paths. Called on watchdog's thread."""

    def __init__(self):
        self._lock = Lock()
        self._paths = set()

    def __call__(self, paths):
        with self._lock:
            self._paths.update(paths)

    @property
    def paths(self):
        with self._lock:
            return set(self._paths)


def keep_all(path, is_folder):
    return True


def settle():
    """Give the OS time to deliver events that shouldn't come."""
    time.sleep(0.3)


@pytest.fixture
def make_watcher():
    watchers = []

    def make(keep=keep_all, poll_seconds=300):
        recorder = Recorder()
        watcher = FolderWatcher(keep=keep, on_change=recorder, poll_seconds=poll_seconds)
        watchers.append(watcher)
        return watcher, recorder

    yield make
    for watcher in watchers:
        watcher.stop()


# Real events


def test_new_file_is_reported(make_watcher, tmp_path):
    watcher, recorder = make_watcher()
    watcher.watch([tmp_path])

    path = tmp_path / "backup.py"
    path.write_text("print('hi')", encoding="utf-8")

    wait_until(lambda: path in recorder.paths)


def test_move_reports_both_paths(make_watcher, tmp_path):
    old = tmp_path / "old.py"
    old.write_text("print('hi')", encoding="utf-8")
    watcher, recorder = make_watcher()
    watcher.watch([tmp_path])

    new = old.rename(tmp_path / "new.py")

    wait_until(lambda: {old, new} <= recorder.paths)


def test_rejected_paths_are_not_reported(make_watcher, tmp_path):
    watcher, recorder = make_watcher(keep=lambda path, is_folder: path.suffix != ".tmp")
    watcher.watch([tmp_path])

    (tmp_path / "draft.tmp").write_text("x", encoding="utf-8")
    kept = tmp_path / "backup.py"
    kept.write_text("x", encoding="utf-8")

    wait_until(lambda: kept in recorder.paths)
    assert all(path.suffix != ".tmp" for path in recorder.paths)


def test_folder_no_longer_watched_is_not_reported(make_watcher, tmp_path):
    kept, dropped = tmp_path / "kept", tmp_path / "dropped"
    kept.mkdir()
    dropped.mkdir()
    watcher, recorder = make_watcher()
    watcher.watch([kept, dropped])

    watcher.watch([kept])
    (dropped / "a.py").write_text("x", encoding="utf-8")
    settle()

    assert recorder.paths == set()


def test_missing_folder_is_skipped(make_watcher, tmp_path):
    watcher, recorder = make_watcher()

    assert watcher.watch([tmp_path / "unplugged", tmp_path]) == [tmp_path]
    path = tmp_path / "backup.py"
    path.write_text("x", encoding="utf-8")

    wait_until(lambda: path in recorder.paths)


def test_folder_made_again_is_watched_again(make_watcher, tmp_path):
    folder = tmp_path / "drive"
    folder.mkdir()
    watcher, recorder = make_watcher()
    watcher.watch([folder])
    folder.rmdir()
    folder.mkdir()

    watcher.watch([folder])
    path = folder / "backup.py"
    path.write_text("x", encoding="utf-8")

    wait_until(lambda: path in recorder.paths)


def test_polled_folder_reports_changes(make_watcher, tmp_path):
    watcher, recorder = make_watcher(poll_seconds=0.1)
    watcher.watch([tmp_path], polled=[tmp_path])

    path = tmp_path / "backup.py"
    path.write_text("x", encoding="utf-8")

    wait_until(lambda: path in recorder.paths)


def test_folder_switched_to_polling_is_still_watched(make_watcher, tmp_path):
    watcher, recorder = make_watcher(poll_seconds=0.1)
    watcher.watch([tmp_path])

    assert watcher.watch([tmp_path], polled=[tmp_path]) == [tmp_path]
    path = tmp_path / "backup.py"
    path.write_text("x", encoding="utf-8")

    wait_until(lambda: path in recorder.paths)


def test_stopped_watcher_reports_nothing(make_watcher, tmp_path):
    watcher, recorder = make_watcher()
    watcher.watch([tmp_path])

    watcher.stop()
    (tmp_path / "backup.py").write_text("x", encoding="utf-8")
    settle()

    assert recorder.paths == set()


# Lost events (can't be caused on purpose)


def test_lost_events_report_the_whole_folder(tmp_path):
    recorder = Recorder()
    handler = _Handler(lambda path, is_folder: False, recorder)

    handler.dispatch(EventsLostEvent(str(tmp_path), is_directory=True))
    handler.dispatch(FileCreatedEvent(str(tmp_path / "rejected.py")))

    assert recorder.paths == {tmp_path}
