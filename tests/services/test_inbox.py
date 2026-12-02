from pathlib import Path

from app.services.inbox import Inbox
from app.services.models.scan import ScanRequest

A = Path("/home/ana/a")
B = Path("/home/ana/b")


def test_take_is_none_when_empty():
    assert Inbox().take() is None


def test_take_returns_the_request_once():
    inbox = Inbox()
    inbox.add([A])

    assert inbox.take() == ScanRequest(paths=[A])
    assert inbox.take() is None


def test_empty_paths_queue_nothing():
    inbox = Inbox()
    inbox.add([])

    assert inbox.take() is None


def test_paths_add_up():
    inbox = Inbox()
    inbox.add([B])

    assert inbox.add([A, B]) == ScanRequest(paths=[A, B])


def test_full_scan_absorbs_paths():
    inbox = Inbox()
    inbox.add([A])
    inbox.add(None)

    assert inbox.add([B]) == ScanRequest(paths=None)


def test_wait_returns_right_away_after_add():
    inbox = Inbox()
    inbox.add(None)

    inbox.wait(timeout=10)  # the test would hang if it didn't return
