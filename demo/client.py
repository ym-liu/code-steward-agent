"""Shared by the demo steps: talks to the API and prints readable output."""

import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx2

from demo.server import DEMO_FOLDER, PORT


def run(step: Callable[[httpx2.Client], None]) -> None:
    """Runs a step against the demo server, only that one: steps change files."""
    with httpx2.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=60) as client:
        try:
            watched = find_watched(client)
        except httpx2.ConnectError:
            sys.exit("The demo server isn't running. In another terminal: uv run python -m demo.server")
        if watched != DEMO_FOLDER / "scripts":
            sys.exit(f"Port {PORT} is a Code Kamaji on {watched}, not the demo: stop it, then start demo.server")
        try:
            step(client)
        except KeyboardInterrupt:
            sys.exit("\nStopped")


def get(client: httpx2.Client, path: str, **params) -> dict:
    response = client.get(path, params=params)
    response.raise_for_status()
    return response.json()


def post(client: httpx2.Client, path: str, body: dict | None = None) -> dict:
    response = client.post(path, json=body)
    response.raise_for_status()
    return response.json()


def find_watched(client: httpx2.Client) -> Path:
    return Path(get(client, "/config")["config"]["watched_folders"][0])


def find_file(client: httpx2.Client, relative_path: str) -> dict | None:
    watched = find_watched(client)
    artifacts = get(client, "/artifacts")["items"]
    return next((artifact for artifact in artifacts if relative(artifact["path"], watched) == relative_path), None)


def relative(path: str, folder: Path) -> str:
    return Path(path).relative_to(folder).as_posix()


def wait_until[T](check: Callable[[], T | None], what: str, timeout: float = 60) -> T:
    """Calls `check` until it returns something truthy, with a dot per second."""
    print(f"  Waiting for {what}", end="", flush=True)
    start = time.monotonic()
    dots = 0
    while not (result := check()):
        waited = time.monotonic() - start
        if waited > timeout:
            sys.exit(f"\n  Gave up after {timeout:.0f}s: look at the server's terminal")
        if waited > dots + 1:
            print(".", end="", flush=True)
            dots += 1
        time.sleep(0.2)
    print(f" {time.monotonic() - start:.1f}s")
    return result


def title(text: str) -> None:
    print(f"\n{'=' * 70}\n  {text}\n{'=' * 70}")


def section(text: str) -> None:
    print(f"\n>> {text}")


def pause(text: str) -> None:
    input(f"\n   [Press Enter to {text}]")
