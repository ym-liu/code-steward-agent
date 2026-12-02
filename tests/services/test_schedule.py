from datetime import UTC, datetime, timedelta

from app.services.models.scan import ScanTrigger
from app.services.schedule import FIRST_RETRY, MAX_RETRY, FullScanSchedule

DAY = timedelta(days=1)


def seconds_until(schedule):
    return (schedule.due_at(DAY) - datetime.now(UTC)).total_seconds()


def test_startup_scan_is_due_right_away():
    schedule = FullScanSchedule()

    assert schedule.is_due(DAY)
    assert schedule.trigger() == ScanTrigger.STARTUP


def test_next_one_is_an_interval_after_the_last():
    schedule = FullScanSchedule()
    schedule.done()

    assert not schedule.is_due(DAY)
    assert seconds_until(schedule) > DAY.total_seconds() - 5
    assert schedule.trigger() == ScanTrigger.SCHEDULED


def test_config_change_makes_it_due_right_away():
    schedule = FullScanSchedule()
    schedule.done()

    schedule.config_changed()

    assert schedule.is_due(DAY)
    assert schedule.trigger() == ScanTrigger.CONFIG_CHANGED


def test_config_change_before_the_startup_scan_keeps_it_a_startup_scan():
    schedule = FullScanSchedule()

    schedule.config_changed()

    assert schedule.trigger() == ScanTrigger.STARTUP


def test_failures_retry_with_doubling_pauses_up_to_the_max():
    schedule = FullScanSchedule()

    schedule.failed()
    first = seconds_until(schedule)
    schedule.failed()
    second = seconds_until(schedule)
    for _ in range(10):
        schedule.failed()

    assert first <= FIRST_RETRY.total_seconds() < second
    assert seconds_until(schedule) <= MAX_RETRY.total_seconds()


def test_success_ends_the_retries():
    schedule = FullScanSchedule()
    schedule.failed()

    schedule.done()

    assert seconds_until(schedule) > DAY.total_seconds() - 5
