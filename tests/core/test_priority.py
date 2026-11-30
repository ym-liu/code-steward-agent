import subprocess
import sys

import psutil

# Linux and macOS can't raise priority back without root, so this runs in its own Python process.
SCRIPT = """
import psutil
from app.core.priority import lower_priority

lower_priority()
process = psutil.Process()
print(process.nice(), process.ionice() if not psutil.MACOS else None)
"""


def test_lowers_cpu_and_disk_priority():
    result = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, check=True)

    cpu, disk = result.stdout.split()
    if psutil.WINDOWS:
        assert int(cpu) == psutil.IDLE_PRIORITY_CLASS
        assert int(disk) == psutil.IOPRIO_VERYLOW
    else:
        assert int(cpu) == 19
