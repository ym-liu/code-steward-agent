from contextlib import suppress

import psutil


class SystemMonitor:
    """CPU, memory and power of this computer."""

    def __init__(self) -> None:
        psutil.cpu_percent(interval=None)  # the first call only starts measuring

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

    def _processes_percent(self, name: str) -> float:
        # process_iter keeps the same Process objects between calls, so cpu_percent measures since the last call
        total = 0.0
        for process in psutil.process_iter(["name"]):
            if name in (process.info["name"] or "").lower():
                with suppress(psutil.Error):
                    total += process.cpu_percent(interval=None)
        return total / self.cpu_count()  # psutil gives a share of one core
