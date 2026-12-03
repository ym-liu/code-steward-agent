"""Walks through Code Kamaji on a copy of demo/files: `uv run python -m demo.run`."""

import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import uvicorn
import yaml

from app.main import create_app

DEMO_FILES = Path(__file__).parent / "files"
PORT = 8000
WAIT_SECONDS = 15

# Older copies, so the newest reports/report.py is the family's mainline
AGES = {Path("archive") / "report.py": timedelta(days=30), Path("backup") / "report_copy.py": timedelta(days=7)}


def main() -> None:
    workspace = Path(tempfile.mkdtemp(prefix="code-kamaji-demo-"))
    config_path = prepare_workspace(workspace)
    server = uvicorn.Server(uvicorn.Config(create_app(config_path), port=PORT, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_until(lambda: server.started)

    with httpx2.Client(base_url=f"http://127.0.0.1:{PORT}") as client:
        walk_through(client, workspace)

    print(f"\nStill running: try http://localhost:{PORT}/docs. Files in {workspace}. Ctrl+C to stop.")
    try:
        while thread.is_alive():
            thread.join(0.5)  # a timeout, so Ctrl+C works on Windows
    except KeyboardInterrupt:
        server.should_exit = True
        thread.join()


def prepare_workspace(workspace: Path) -> Path:
    """Copies the demo files to `workspace/watched` and writes a config for them. Returns the config's path."""
    watched = workspace / "watched"
    shutil.copytree(DEMO_FILES, watched)
    now = datetime.now(UTC)
    for path in watched.rglob("*"):
        modified_at = (now - AGES.get(path.relative_to(watched), timedelta())).timestamp()
        os.utime(path, (modified_at, modified_at))

    config = {
        "watched_folders": [watched.as_posix()],
        "database_path": (workspace / "kamaji.sqlite3").as_posix(),
        "log_path": (workspace / "kamaji.log").as_posix(),
        "library_path": (workspace / "library").as_posix(),
        "watcher_batch": {"max_paths": 1000, "quiet_seconds": 1, "max_wait_seconds": 5},
    }
    config_path = workspace / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return config_path


def walk_through(client: httpx2.Client, workspace: Path) -> None:
    watched = workspace / "watched"
    library = workspace / "library"
    _title("1. The agent scans the watched folder at startup")
    _wait_until(lambda: _get(client, "/system/status")["last_scan"] is not None)
    status = _get(client, "/system/status")
    scan = status["last_scan"]
    print(f"State: {status['state']}. Watching: {', '.join(status['watched_folders'])}")
    print(f"First scan: {scan['created']} new files, {scan['skipped']} skipped")

    _title("2. Every file gets a kind, from its name and first bytes")
    artifacts = _get(client, "/artifacts")["items"]
    for artifact in artifacts:
        language = artifact["language"] or ""
        print(f"  {_relative(artifact, watched):<26} {artifact['kind']:<14} {language:<8} {artifact['reasons'][-1]}")

    _title("3. Sensitive files are never copied to the library or sent to AI")
    for artifact in _get(client, "/artifacts", sensitive=True)["items"]:
        print(f"  {_relative(artifact, watched):<26} {artifact['sensitive_reason']}")

    _title("4. Copies and edited copies form a family")
    report = next(artifact for artifact in artifacts if _relative(artifact, watched) == "reports/report.py")
    for member in _get(client, f"/artifacts/{report['id']}")["family"]:
        print(f"  {_relative(member, watched):<26} {member['relation']}")

    _title("5. The watcher sees edits, no full scan needed")
    helpers = next(artifact for artifact in artifacts if _relative(artifact, watched) == "reports/helpers.py")
    with (watched / "reports" / "helpers.py").open("a", encoding="utf-8") as file:
        file.write('\n\ndef shout(text):\n    return text.upper() + "!"\n')
    print("Added a function to reports/helpers.py...")
    _wait_until(lambda: _get(client, f"/artifacts/{helpers['id']}")["size"] != helpers["size"])
    updated = _get(client, f"/artifacts/{helpers['id']}")
    print(f"  Saved: {helpers['size']} -> {updated['size']} bytes, still {updated['kind']}")

    _title("6. A plan says where each file would go in the library. Nothing is copied yet")
    plan = client.post("/library/plan")
    plan.raise_for_status()
    for file in _get(client, "/library/plan")["items"]:
        where = file["target"] or "skip: " + file["reason"].replace(f"{watched}{os.sep}", "")
        print(f"  {Path(file['source']).relative_to(watched).as_posix():<26} {where}")

    _title("7. Running the plan copies the files into the library, as one git commit you can undo")
    client.post("/library/runs", json={"plan_id": plan.json()["id"]}).raise_for_status()
    _wait_until(lambda: _get(client, "/library/runs")["status"]["state"] != "copying")
    for run in _get(client, "/library/runs")["items"]:
        print(f"  {run['commit'][:7]} {run['message']}")
    print(f"  Library: {library}, with INDEX.md listing every copy")

    _title("8. Everything the agent did is in the log")
    for entry in reversed(_get(client, "/logs", limit=5)["items"]):
        print(f"  {entry['level']:<7} {entry['message']}")


def _get(client: httpx2.Client, path: str, **params) -> dict:
    response = client.get(path, params=params)
    response.raise_for_status()
    return response.json()


def _relative(item: dict, watched: Path) -> str:
    return Path(item["path"]).relative_to(watched).as_posix()


def _title(text: str) -> None:
    print(f"\n{text}")


def _wait_until(condition: Callable[[], object]) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        if time.monotonic() > deadline:
            raise TimeoutError("Code Kamaji took too long, see the log")
        time.sleep(0.1)


if __name__ == "__main__":
    main()
