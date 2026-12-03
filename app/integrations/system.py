from contextlib import suppress

import psutil


class SystemMonitor:
    """CPU, memory and power of this computer."""

    def __init__(self) -> None:
        psutil.cpu_percent(interval=None)  # the first call only starts measuring
        self._own_process = psutil.Process()
        self._own_process.cpu_percent(interval=None)

    def cpu_percent(self, *, excluding: str | None = None) -> float:
        """System CPU use since the last call, 0 to 100. `excluding`: leave out processes with it in their name."""
        total = psutil.cpu_percent(interval=None)
        if excluding is None:
            return total
        return max(0.0, total - self._processes_percent(excluding))

    def cpu_count(self) -> int:
        return psutil.cpu_count() or 1

    def available_memory(self) -> int:
        """Bytes."""
        return psutil.virtual_memory().available

    def on_battery(self) -> bool:
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return battery is not None and not battery.power_plugged

    def own_usage(self) -> tuple[float, int]:
        """This process: CPU use since the last call (0 to 100, of all cores) and memory in bytes."""
        with self._own_process.oneshot():
            cpu = self._own_process.cpu_percent(interval=None) / self.cpu_count()
            return cpu, self._own_process.memory_info().rss

    def memory_of(self, name: str) -> int | None:
        """Bytes used by processes with `name` in their name. `None` if none is running."""
        sizes = []
        for process in psutil.process_iter(["name", "memory_info"]):
            if name in (process.info["name"] or "").lower() and process.info["memory_info"] is not None:
                sizes.append(process.info["memory_info"].rss)
        return sum(sizes) if sizes else None

    def _processes_percent(self, name: str) -> float:
        # process_iter keeps the same Process objects between calls, so cpu_percent measures since the last call
        total = 0.0
        for process in psutil.process_iter(["name"]):
            if name in (process.info["name"] or "").lower():
                with suppress(psutil.Error):
                    total += process.cpu_percent(interval=None)
        return total / self.cpu_count()  # psutil gives a share of one core
