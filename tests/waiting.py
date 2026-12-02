import time


def wait_until(condition, timeout=5.0):
    """Poll `condition` until it's truthy, for work done on other threads."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)
