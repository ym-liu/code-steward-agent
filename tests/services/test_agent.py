import time
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.integrations.watcher import FolderWatcher
from app.services import schedule as schedule_module
from app.services.agent import Agent
from app.services.errors import AgentStateError, OutOfScopeError
from app.services.inbox import Inbox
from app.services.models.agent import AgentState
from app.services.models.scan import ScanCounts, ScanRun, ScanStatus, ScanTrigger
from app.services.models.settings import BatchLimits, Settings
from app.services.scanner import Scanner
from tests.waiting import wait_until

DAY = timedelta(days=1)
BATCHED = "batched"  # FakeScanner's trigger for watcher batches, which have none
HOME = Path("/home/ana")
TOOLS = Path("/home/ana/tools")
MISSING = Path("/media/usb")
BATCH = BatchLimits(max_paths=100, quiet=timedelta(milliseconds=10), max_wait=timedelta(seconds=1))


def make_settings(**changes):
    settings = Settings(
        watched_folders=[HOME],
        deny_paths=[],
        library_path=HOME / "library",
        ignore=[],
        max_file_size=1000,
        full_scan_interval=DAY,
        watcher_batch=BATCH,
    )
    return replace(settings, **changes)


class FakeWatcher(FolderWatcher):
    """Records the watched folders. Empty once stopped. Folders in `missing` can't be watched."""

    def __init__(self):
        self.folders = []
        self.polled = None
        self.missing = {MISSING}

    def watch(self, folders, polled=None):
        self.folders = [folder for folder in folders if folder not in self.missing]
        self.polled = polled
        return self.folders

    def stop(self):
        self.folders = []


class FakeScanner(Scanner):
    """Records each scan and untracked folder. Can fail, block until stopped, or call some paths out of scope."""

    def __init__(self, *, fail_times=0, block=False, out_of_scope=(), settings=None):
        self.settings = settings or make_settings()
        self.triggers = []
        self.paths = []
        self.untracked = []
        self._fail_times = fail_times
        self.block = block
        self._out_of_scope = out_of_scope
        self.running = None

    def running_scan(self):
        return self.running

    def find_out_of_scope(self, paths):
        return [path for path in paths if path in self._out_of_scope]

    def is_in_scope(self, path, is_folder):
        return path not in self._out_of_scope

    def use_settings(self, settings):
        self.settings = settings

    def untrack_folders(self, folders):
        if folders:
            self.untracked.append(folders)

    def interrupt_leftover_runs(self):
        pass

    def run_scan(self, trigger, paths=None, stop=None):
        self.triggers.append(trigger)
        self.paths.append(paths)
        if len(self.triggers) <= self._fail_times:
            raise RuntimeError("disk on fire")
        if self.block and stop is not None:
            self.running = ScanRun(trigger=trigger, started_at=datetime.now(UTC))
            stop.wait()
            self.running = None
            return ScanRun(trigger=trigger, started_at=datetime.now(UTC), status=ScanStatus.INTERRUPTED)
        return ScanRun(trigger=trigger, started_at=datetime.now(UTC), status=ScanStatus.COMPLETED)

    def check_changes(self, paths, stop=None):
        scan = self.run_scan(BATCHED, paths, stop)
        return None if scan.status == ScanStatus.INTERRUPTED else ScanCounts()


@pytest.fixture
def make_agent():
    agents = []

    def make(scanner, *, inbox=None, watcher=None):
        inbox = inbox or Inbox(BATCH)
        agent = Agent(scanner=scanner, inbox=inbox, watcher=watcher or FakeWatcher(), settings=scanner.settings)
        agents.append(agent)
        return agent

    yield make
    for agent in agents:
        with suppress(AgentStateError):
            agent.stop()
        agent.join()


# Start and stop


def test_start_runs_a_startup_scan(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)

    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    status = agent.status()
    assert scanner.triggers == [ScanTrigger.STARTUP]
    assert status.state == AgentState.RUNNING
    assert status.next_scan_at is not None


def test_start_twice_is_rejected(make_agent):
    agent = make_agent(FakeScanner())
    agent.start()

    with pytest.raises(AgentStateError):
        agent.start()


def test_stop_ends_the_loop(make_agent):
    agent = make_agent(FakeScanner())
    agent.start()

    agent.stop()
    agent.join()

    assert agent.status().state == AgentState.STOPPED
    assert agent.status().next_scan_at is None


def test_stop_when_stopped_is_rejected(make_agent):
    with pytest.raises(AgentStateError):
        make_agent(FakeScanner()).stop()


def test_stop_reaches_a_running_scan(make_agent):
    scanner = FakeScanner(block=True)
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: agent.status().running_scan is not None)

    agent.stop()
    agent.join()

    assert agent.status().last_scan.status == ScanStatus.INTERRUPTED


def test_can_start_again_after_stopping(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: scanner.triggers)
    agent.stop()
    agent.join()

    agent.start()
    wait_until(lambda: len(scanner.triggers) == 2)


# Schedule


def test_scans_again_after_the_interval(make_agent):
    scanner = FakeScanner(settings=make_settings(full_scan_interval=timedelta(milliseconds=10)))
    agent = make_agent(scanner)
    agent.start()

    wait_until(lambda: len(scanner.triggers) >= 2)

    assert scanner.triggers[:2] == [ScanTrigger.STARTUP, ScanTrigger.SCHEDULED]


# Errors


def test_failed_scan_is_retried_and_error_cleared(make_agent, monkeypatch):
    monkeypatch.setattr(schedule_module, "FIRST_RETRY", timedelta(milliseconds=10))
    scanner = FakeScanner(fail_times=1)
    agent = make_agent(scanner)
    agent.start()

    wait_until(lambda: agent.status().last_scan is not None)

    assert len(scanner.triggers) == 2
    assert agent.status().error is None


def test_failed_scan_shows_its_error(make_agent):
    agent = make_agent(FakeScanner(fail_times=1))
    agent.start()

    wait_until(lambda: agent.status().error is not None)

    assert agent.status().error == "disk on fire"


# Requests


def test_request_runs_a_manual_scan_of_those_paths(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    agent.request_scan([TOOLS])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert scanner.triggers[1] == ScanTrigger.MANUAL
    assert scanner.paths[1] == [TOOLS]


def test_requested_full_scan_restarts_the_schedule(make_agent):
    agent = make_agent(FakeScanner())
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)
    first_next = agent.status().next_scan_at

    agent.request_scan(None)
    wait_until(lambda: agent.status().next_scan_at not in (None, first_next))  # None while the scan runs

    assert agent.status().next_scan_at > first_next


def test_request_when_stopped_is_rejected(make_agent):
    with pytest.raises(AgentStateError):
        make_agent(FakeScanner()).request_scan(None)


def test_request_with_out_of_scope_paths_queues_nothing(make_agent):
    outside = Path("C:/Windows")
    scanner = FakeScanner(out_of_scope=[outside])
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    with pytest.raises(OutOfScopeError) as raised:
        agent.request_scan([TOOLS, outside])

    assert raised.value.paths == [outside]
    assert len(scanner.triggers) == 1


# Reload


def started(make_agent, scanner):
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)
    return agent


def test_reload_reports_what_changed(make_agent):
    agent = make_agent(FakeScanner())

    changes = agent.update_settings(make_settings(watched_folders=[TOOLS], ignore=["build/"]), restart_required=[])

    assert changes.changed == ["watched_folders", "ignore"]
    assert (changes.added_folders, changes.removed_folders) == ([TOOLS], [HOME])


def test_removed_folder_is_untracked_and_added_folder_scanned(make_agent):
    scanner = FakeScanner()
    agent = started(make_agent, scanner)

    agent.update_settings(make_settings(watched_folders=[TOOLS]), restart_required=[])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert scanner.untracked == [[HOME]]
    assert (scanner.triggers[1], scanner.paths[1]) == (ScanTrigger.CONFIG_CHANGED, [TOOLS])


def test_new_ignore_rules_run_a_full_scan(make_agent):
    scanner = FakeScanner()
    agent = started(make_agent, scanner)

    agent.update_settings(make_settings(ignore=["build/"]), restart_required=[])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert (scanner.triggers[1], scanner.paths[1]) == (ScanTrigger.CONFIG_CHANGED, None)


def test_no_next_scan_while_a_full_scan_runs(make_agent):
    scanner = FakeScanner(block=True)
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: scanner.triggers)

    assert agent.status().next_scan_at is None


def test_reload_interrupts_and_redoes_the_running_scan(make_agent):
    scanner = FakeScanner(block=True)
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: scanner.triggers)

    agent.update_settings(make_settings(ignore=["build/"]), restart_required=[])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert agent.status().last_scan.status == ScanStatus.INTERRUPTED
    assert scanner.triggers == [ScanTrigger.STARTUP, ScanTrigger.STARTUP]


def test_new_interval_moves_the_next_full_scan(make_agent):
    agent = started(make_agent, FakeScanner())
    before = agent.status().next_scan_at

    agent.update_settings(make_settings(full_scan_interval=2 * DAY), restart_required=[])
    wait_until(lambda: agent.status().next_scan_at != before)

    assert agent.status().next_scan_at - before == DAY


def test_reload_while_stopped_applies_at_start(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)
    agent.update_settings(make_settings(watched_folders=[HOME, TOOLS]), restart_required=[])

    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    assert scanner.settings.watched_folders == [HOME, TOOLS]
    assert scanner.triggers == [ScanTrigger.STARTUP]  # the startup scan covers the added folder


def test_restart_required_shows_in_the_status(make_agent):
    agent = make_agent(FakeScanner())

    agent.update_settings(make_settings(), restart_required=["database_path"])

    assert agent.status().restart_required == ["database_path"]


# Watcher


def test_watches_the_folders_while_running(make_agent):
    watcher = FakeWatcher()
    agent = make_agent(FakeScanner(), watcher=watcher)

    agent.start()
    wait_until(lambda: watcher.folders == [HOME])
    agent.stop()
    agent.join()

    assert watcher.folders == []


def test_reload_watches_the_new_folders(make_agent):
    watcher = FakeWatcher()
    scanner = FakeScanner()
    agent = make_agent(scanner, watcher=watcher)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    agent.update_settings(make_settings(watched_folders=[TOOLS]), restart_required=[])

    wait_until(lambda: watcher.folders == [TOOLS])


def test_reload_polls_the_new_poll_folders(make_agent):
    watcher = FakeWatcher()
    agent = make_agent(FakeScanner(), watcher=watcher)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    agent.update_settings(make_settings(poll_folders=[HOME]), restart_required=[])

    wait_until(lambda: watcher.polled == [HOME])


def test_changes_run_as_a_watcher_batch(make_agent):
    inbox = Inbox(BATCH)
    scanner = FakeScanner()
    agent = make_agent(scanner, inbox=inbox)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    inbox.add_changes([TOOLS])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert (scanner.triggers[1], scanner.paths[1]) == (BATCHED, [TOOLS])
    assert agent.status().last_scan.trigger == ScanTrigger.STARTUP  # batches aren't scan runs


def test_full_scan_covers_waiting_changes(make_agent):
    inbox = Inbox(BATCH)
    scanner = FakeScanner()
    agent = make_agent(scanner, inbox=inbox)
    inbox.add_changes([TOOLS])

    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)
    time.sleep(10 * BATCH.quiet.total_seconds())

    assert scanner.triggers == [ScanTrigger.STARTUP]


def test_interrupted_batch_is_redone(make_agent):
    inbox = Inbox(BATCH)
    scanner = FakeScanner()
    agent = make_agent(scanner, inbox=inbox)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)
    scanner.block = True
    inbox.add_changes([TOOLS])
    wait_until(lambda: len(scanner.triggers) == 2)

    scanner.block = False
    agent.update_settings(make_settings(max_file_size=2000), restart_required=[])
    wait_until(lambda: len(scanner.triggers) == 3)

    assert (scanner.triggers[2], scanner.paths[2]) == (BATCHED, [TOOLS])


def test_working_batch_clears_the_error(make_agent):
    inbox = Inbox(BATCH)
    agent = make_agent(FakeScanner(fail_times=1), inbox=inbox)
    agent.start()
    wait_until(lambda: agent.status().error is not None)

    inbox.add_changes([TOOLS])

    wait_until(lambda: agent.status().error is None)


def test_status_shows_watched_and_unwatched_folders(make_agent):
    agent = make_agent(FakeScanner(settings=make_settings(watched_folders=[HOME, MISSING])))
    agent.start()
    wait_until(lambda: agent.status().watched_folders)

    status = agent.status()

    assert (status.watched_folders, status.unwatched_folders) == ([HOME], [MISSING])


def test_reported_changes_skip_out_of_scope_paths(make_agent):
    scanner = FakeScanner(out_of_scope=[MISSING])
    agent = started(make_agent, scanner)

    reported = agent.report_changes([TOOLS, MISSING])

    assert (reported.accepted, reported.ignored) == ([TOOLS], [MISSING])
    wait_until(lambda: (BATCHED, [TOOLS]) in zip(scanner.triggers, scanner.paths, strict=True))


def test_reported_changes_need_a_running_agent(make_agent):
    with pytest.raises(AgentStateError):
        make_agent(FakeScanner()).report_changes([TOOLS])


def test_missing_folder_that_comes_back_is_watched_and_scanned(make_agent, monkeypatch):
    monkeypatch.setattr("app.services.agent.MISSING_FOLDER_RETRY_SECONDS", 0.05)
    watcher = FakeWatcher()
    scanner = FakeScanner(settings=make_settings(watched_folders=[HOME, MISSING]))
    agent = make_agent(scanner, watcher=watcher)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    watcher.missing = set()  # plugged back in

    wait_until(lambda: len(scanner.triggers) == 2)
    assert (scanner.triggers[1], scanner.paths[1]) == (ScanTrigger.FOLDER_RETURNED, [MISSING])
    assert agent.status().unwatched_folders == []
