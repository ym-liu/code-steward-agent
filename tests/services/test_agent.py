import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services import agent as agent_module
from app.services.agent import MAX_RETRY, Agent, _next_retry
from app.services.errors import AgentStateError, OutOfScopeError
from app.services.inbox import Inbox
from app.services.models.agent import AgentState
from app.services.models.scan import ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.scanner import Scanner

DAY = timedelta(days=1)


class FakeScanner(Scanner):
    """Records each scan. Can fail, block until stopped, or call some paths out of scope."""

    def __init__(self, *, fail_times=0, block=False, out_of_scope=()):
        self.triggers = []
        self.paths = []
        self._fail_times = fail_times
        self._block = block
        self._out_of_scope = out_of_scope

    def find_out_of_scope(self, paths):
        return [path for path in paths if path in self._out_of_scope]

    def run_scan(self, trigger, paths=None, stop=None):
        self.triggers.append(trigger)
        self.paths.append(paths)
        if len(self.triggers) <= self._fail_times:
            raise RuntimeError("disk on fire")
        if self._block and stop is not None:
            stop.wait()
            return ScanRun(trigger=trigger, started_at=datetime.now(UTC), status=ScanStatus.INTERRUPTED)
        return ScanRun(trigger=trigger, started_at=datetime.now(UTC), status=ScanStatus.COMPLETED)


@pytest.fixture
def scan_runs(engine):
    return ScanRunRepository(engine)


@pytest.fixture
def make_agent(scan_runs):
    agents = []

    def make(scanner, interval=DAY):
        agent = Agent(scanner=scanner, scan_runs=scan_runs, inbox=Inbox(), full_scan_interval=interval)
        agents.append(agent)
        return agent

    yield make
    for agent in agents:
        with suppress(AgentStateError):
            agent.stop()
        agent.join()


def wait_until(condition, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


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
    wait_until(lambda: scanner.triggers)

    agent.stop()
    agent.join()

    assert agent.status().last_scan.status == ScanStatus.INTERRUPTED


def test_can_start_again_after_stopping(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)
    agent.start()
    agent.stop()
    agent.join()

    agent.start()
    wait_until(lambda: len(scanner.triggers) == 2)


# Schedule


def test_scans_again_after_the_interval(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner, interval=timedelta(milliseconds=10))
    agent.start()

    wait_until(lambda: len(scanner.triggers) >= 2)

    assert scanner.triggers[:2] == [ScanTrigger.STARTUP, ScanTrigger.SCHEDULED]


# Errors


def test_failed_scan_is_retried_and_error_cleared(make_agent, monkeypatch):
    monkeypatch.setattr(agent_module, "FIRST_RETRY", timedelta(milliseconds=10))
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


def test_retry_pause_doubles_up_to_the_max():
    assert _next_retry(timedelta(minutes=1)) == timedelta(minutes=2)
    assert _next_retry(MAX_RETRY) == MAX_RETRY


# Requests


def test_request_runs_a_manual_scan_of_those_paths(make_agent):
    scanner = FakeScanner()
    agent = make_agent(scanner)
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    agent.request_scan([Path("/home/ana/tools")])
    wait_until(lambda: len(scanner.triggers) == 2)

    assert scanner.triggers[1] == ScanTrigger.MANUAL
    assert scanner.paths[1] == [Path("/home/ana/tools")]


def test_requested_full_scan_restarts_the_schedule(make_agent):
    agent = make_agent(FakeScanner())
    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)
    first_next = agent.status().next_scan_at

    agent.request_scan(None)
    wait_until(lambda: agent.status().next_scan_at != first_next)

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
        agent.request_scan([Path("/home/ana/tools"), outside])

    assert raised.value.paths == [outside]
    assert len(scanner.triggers) == 1


# Leftover runs


def test_runs_cut_off_by_a_crash_become_interrupted(make_agent, scan_runs):
    leftover = ScanRun(trigger=ScanTrigger.STARTUP, started_at=datetime.now(UTC))
    scan_runs.save(leftover)
    agent = make_agent(FakeScanner())

    agent.start()
    wait_until(lambda: agent.status().last_scan is not None)

    assert scan_runs.get(leftover.id).status == ScanStatus.INTERRUPTED
