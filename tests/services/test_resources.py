from app.services.resources import ResourceMeter

MB = 1024 * 1024


class FakeMonitor:
    def __init__(self, ollama_memory):
        self.ollama_memory = ollama_memory

    def own_usage(self):
        return 12.34, 80 * MB

    def memory_of(self, name):
        return self.ollama_memory if name == "ollama" else None


def test_reads_own_use_and_file_sizes(tmp_path):
    (tmp_path / "kamaji.sqlite3").write_bytes(b"x" * MB)
    (tmp_path / "kamaji.sqlite3-wal").write_bytes(b"x" * MB)
    (tmp_path / "kamaji.log").write_bytes(b"x" * (MB // 2))

    resources = ResourceMeter(FakeMonitor(3000 * MB), tmp_path / "kamaji.sqlite3", tmp_path / "kamaji.log").read()

    assert (resources.cpu_percent, resources.memory_mb) == (12.3, 80)
    assert (resources.db_size_mb, resources.log_size_mb, resources.ollama_memory_mb) == (2, 0.5, 3000)


def test_ollama_is_none_when_not_running(tmp_path):
    resources = ResourceMeter(FakeMonitor(None), tmp_path / "kamaji.sqlite3", tmp_path / "kamaji.log").read()

    assert (resources.db_size_mb, resources.ollama_memory_mb) == (0, None)
