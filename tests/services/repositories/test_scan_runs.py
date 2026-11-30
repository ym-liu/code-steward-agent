from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.services.models.scan import ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.scan_runs import ScanRunRepository

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)


@pytest.fixture
def repository(engine):
    return ScanRunRepository(engine)


def test_running_scan_comes_back_the_same(repository):
    scan_run = ScanRun(trigger=ScanTrigger.STARTUP, started_at=NOW)

    repository.save(scan_run)

    assert repository.get(scan_run.id) == scan_run


def test_finished_scan_comes_back_the_same(repository):
    scan_run = ScanRun(
        trigger=ScanTrigger.MANUAL,
        started_at=NOW,
        finished_at=NOW,
        status=ScanStatus.FAILED,
        error="disk unplugged",
        created=3,
        modified=2,
        moved=1,
        deleted=1,
        skipped=4,
    )

    repository.save(scan_run)

    assert repository.get(scan_run.id) == scan_run


def test_get_returns_none_for_unknown_id(repository):
    assert repository.get(uuid4()) is None


def test_list_with_status_returns_only_that_status(repository):
    running = ScanRun(trigger=ScanTrigger.STARTUP, started_at=NOW)
    done = ScanRun(trigger=ScanTrigger.STARTUP, started_at=NOW, status=ScanStatus.COMPLETED)
    repository.save(running)
    repository.save(done)

    assert repository.list_with_status(ScanStatus.RUNNING) == [running]
