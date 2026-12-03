from app.integrations.system import SystemMonitor


def test_reads_this_computer():
    monitor = SystemMonitor()

    assert 0 <= monitor.cpu_percent() <= 100
    assert 0 <= monitor.cpu_percent(excluding="ollama") <= 100
    assert monitor.cpu_count() >= 1
    assert monitor.available_memory() > 0
    assert monitor.on_battery() in (True, False)


def test_reads_this_process():
    monitor = SystemMonitor()

    cpu, memory = monitor.own_usage()

    assert 0 <= cpu <= 100
    assert memory > 0
    assert (monitor.memory_of("python") or 0) > 0
    assert monitor.memory_of("no-such-process-name") is None
