from datetime import timedelta
from pathlib import Path

from app.services.inbox import Inbox
from app.services.jobs import BatchJob, JobQueue, ScanJob
from app.services.models.scan import ScanTrigger
from app.services.models.settings import BatchLimits

DAY = timedelta(days=1)
TOOLS = Path("/home/ana/tools")
NOTES = Path("/home/ana/notes.md")
READY_AT_ONCE = BatchLimits(max_paths=1, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=1))


def make_queue(full_scan_done=True):
    """With the startup scan done, unless `full_scan_done` is `False`."""
    inbox = Inbox(READY_AT_ONCE)
    queue = JobQueue(inbox)
    if full_scan_done:
        queue.done(ScanJob(ScanTrigger.STARTUP, None))
    return queue, inbox


def test_nothing_to_do_after_the_startup_scan():
    queue, _ = make_queue()

    assert queue.next(DAY) is None
    assert queue.seconds_until_next(DAY) > 0


def test_startup_scan_is_due_first():
    queue, _ = make_queue(full_scan_done=False)

    assert queue.next(DAY) == ScanJob(ScanTrigger.STARTUP, None)


def test_jobs_come_in_order():
    queue, inbox = make_queue()
    inbox.add_changes([NOTES])
    inbox.add([NOTES])
    queue.add_folders([TOOLS], ScanTrigger.CONFIG_CHANGED)

    jobs = [queue.next(DAY) for _ in range(4)]

    assert jobs == [
        ScanJob(ScanTrigger.CONFIG_CHANGED, [TOOLS]),
        ScanJob(ScanTrigger.MANUAL, [NOTES]),
        BatchJob([NOTES]),
        None,
    ]


def test_due_full_scan_drops_waiting_folders_and_changes():
    queue, inbox = make_queue(full_scan_done=False)
    queue.add_folders([TOOLS], ScanTrigger.CONFIG_CHANGED)
    inbox.add_changes([NOTES])

    assert queue.next(DAY) == ScanJob(ScanTrigger.STARTUP, None)
    assert inbox.take_changes() is None


def test_ready_batch_sets_the_sleep_to_zero():
    queue, inbox = make_queue()
    inbox.add_changes([NOTES])

    assert queue.seconds_until_next(DAY) == 0


def test_config_change_makes_a_full_scan_due():
    queue, _ = make_queue()

    queue.config_changed()

    assert queue.next(DAY) == ScanJob(ScanTrigger.CONFIG_CHANGED, None)


def test_failed_scheduled_full_scan_waits_before_retrying():
    queue, _ = make_queue(full_scan_done=False)

    queue.failed(queue.next(DAY))

    assert queue.next(DAY) is None


def test_redone_jobs_go_back_where_they_came_from():
    queue, inbox = make_queue()

    queue.redo(BatchJob([NOTES]))
    queue.redo(ScanJob(ScanTrigger.MANUAL, [NOTES]))
    queue.redo(ScanJob(ScanTrigger.CONFIG_CHANGED, [TOOLS]))

    assert queue.next(DAY) == ScanJob(ScanTrigger.CONFIG_CHANGED, [TOOLS])
    assert inbox.take() is not None
    assert inbox.take_changes() == [NOTES]


def test_failed_batch_is_retried_after_a_pause():
    queue, inbox = make_queue()
    inbox.add_changes([NOTES])
    job = queue.next(DAY)

    queue.failed(job)

    assert queue.next(DAY) is None
    assert queue.seconds_until_next(DAY) > 30
    assert inbox.take_changes() == [NOTES]


def test_working_batch_ends_the_pause():
    queue, _ = make_queue()
    queue.failed(BatchJob([NOTES]))

    queue.done(BatchJob([TOOLS]))

    assert queue.next(DAY) == BatchJob([NOTES])


def test_folder_scans_keep_their_trigger_and_are_redone():
    queue, _ = make_queue()
    queue.add_folders([TOOLS], ScanTrigger.CONFIG_CHANGED)
    queue.add_folders([NOTES], ScanTrigger.FOLDER_RETURNED)
    queue.add_folders([], ScanTrigger.FOLDER_RETURNED)

    first = queue.next(DAY)
    queue.redo(first)

    assert [queue.next(DAY) for _ in range(3)] == [
        ScanJob(ScanTrigger.FOLDER_RETURNED, [NOTES]),
        ScanJob(ScanTrigger.CONFIG_CHANGED, [TOOLS]),
        None,
    ]
