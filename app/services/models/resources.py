from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class Resources:
    """What Code Kamaji uses of this computer right now."""

    cpu_percent: float  # since the last read, of all cores
    memory_mb: float
    db_size_mb: float
    log_size_mb: float  # old log files included
    ollama_memory_mb: float | None  # `None` if Ollama isn't running
