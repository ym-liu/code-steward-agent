from pathlib import Path
from typing import Protocol

from app.integrations.filesystem import total_size
from app.services.explainer import OLLAMA_PROCESS
from app.services.models.resources import Resources

MB = 1024 * 1024


class UsageMonitor(Protocol):
    def own_usage(self) -> tuple[float, int]: ...
    def memory_of(self, name: str) -> int | None: ...


class ResourceMeter:
    """Reads what Code Kamaji uses: CPU, memory, disk, and Ollama's memory."""

    def __init__(self, monitor: UsageMonitor, database_path: Path, log_path: Path) -> None:
        self._monitor = monitor
        self._database_path = database_path
        self._log_path = log_path

    def read(self) -> Resources:
        cpu, memory = self._monitor.own_usage()
        ollama_memory = self._monitor.memory_of(OLLAMA_PROCESS)
        return Resources(
            cpu_percent=round(cpu, 1),
            memory_mb=round(memory / MB, 1),
            db_size_mb=round(total_size(self._database_path) / MB, 1),
            log_size_mb=round(total_size(self._log_path) / MB, 1),
            ollama_memory_mb=None if ollama_memory is None else round(ollama_memory / MB, 1),
        )
