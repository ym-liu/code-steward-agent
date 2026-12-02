from datetime import timedelta
from pathlib import Path

from app.services import inbox as inbox_module
from app.services.inbox import Inbox
from app.services.models.scan import ScanRequest
from app.services.models.settings import BatchLimits

A = Path("/home/ana/a")
B = Path("/home/ana/b")
C = Path("/home/ana/c")
LIMITS = BatchLimits(max_paths=3, quiet=timedelta(seconds=2), max_wait=timedelta(seconds=10))


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_inbox(clock=None):
    return Inbox(LIMITS, clock or FakeClock())


# Scan requests


def test_take_is_none_when_empty():
    assert make_inbox().take() is None


def test_take_returns_the_request_once():
    inbox = make_inbox()
    inbox.add([A])

    assert inbox.take() == ScanRequest(paths=[A])
    assert inbox.take() is None


def test_empty_paths_queue_nothing():
    inbox = make_inbox()
    inbox.add([])

    assert inbox.take() is None


def test_paths_add_up():
    inbox = make_inbox()
    inbox.add([B])

    assert inbox.add([A, B]) == ScanRequest(paths=[A, B])


def test_full_scan_absorbs_paths():
    inbox = make_inbox()
    inbox.add([A])
    inbox.add(None)

    assert inbox.add([B]) == ScanRequest(paths=None)


def test_wait_returns_right_away_after_add():
    inbox = make_inbox()
    inbox.add(None)

    inbox.wait(timeout=10)  # the test would hang if it didn't return


# Changes


def test_no_changes_means_no_batch():
    inbox = make_inbox()

    assert inbox.take_changes() is None
    assert inbox.seconds_until_changes() is None


def test_batch_is_ready_after_a_quiet_pause():
    clock = FakeClock()
    inbox = make_inbox(clock)
    inbox.add_changes([B])
    clock.now = 1
    inbox.add_changes([A, B])

    assert inbox.take_changes() is None
    assert inbox.seconds_until_changes() == 2

    clock.now = 3
    assert inbox.take_changes() == [A, B]
    assert inbox.take_changes() is None


def test_batch_is_ready_after_the_max_wait_even_if_changes_keep_coming():
    clock = FakeClock()
    inbox = make_inbox(clock)
    for second in range(11):
        clock.now = second
        inbox.add_changes([A])

    assert inbox.take_changes() == [A]


def test_batch_is_ready_right_away_at_max_paths():
    inbox = make_inbox()
    inbox.add_changes([A, B, C])

    assert inbox.take_changes() == [A, B, C]


def test_first_change_wakes_the_loop():
    inbox = make_inbox()
    inbox.add_changes([A])

    inbox.wait(timeout=10)  # the test would hang if it didn't return


def test_dropped_changes_are_gone():
    inbox = make_inbox()
    inbox.add_changes([A, B, C])

    inbox.drop_changes()

    assert inbox.take_changes() is None


def test_new_limits_apply_to_waiting_changes():
    inbox = make_inbox()
    inbox.add_changes([A])

    inbox.use_limits(BatchLimits(max_paths=1, quiet=LIMITS.quiet, max_wait=LIMITS.max_wait))

    assert inbox.take_changes() == [A]


def test_too_many_changes_are_merged_into_their_folders(monkeypatch):
    monkeypatch.setattr(inbox_module, "MAX_WAITING_CHANGES", 2)
    inbox = make_inbox()

    inbox.add_changes([A / "x.py", A / "y.py", B / "z.py"])

    inbox.use_limits(BatchLimits(max_paths=1, quiet=LIMITS.quiet, max_wait=LIMITS.max_wait))
    assert inbox.take_changes() == [A, B]
