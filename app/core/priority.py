import psutil


def lower_priority() -> None:
    """Run at idle CPU and lowest disk priority, so Code Kamaji only uses spare capacity."""
    process = psutil.Process()

    if psutil.WINDOWS:
        process.nice(psutil.IDLE_PRIORITY_CLASS)
        process.ionice(psutil.IOPRIO_VERYLOW)
        return

    process.nice(19)  # lowest on Linux and macOS
    if psutil.LINUX:
        process.ionice(psutil.IOPRIO_CLASS_IDLE)  # macOS has no disk priority
