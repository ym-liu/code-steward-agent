"""Terminal 1: runs Code Kamaji on a fresh copy of demo/files, with its logs: `uv run python -m demo.server`."""

import os
import shutil
import socket
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

DEMO_FILES = Path(__file__).parent / "files"
DEMO_FOLDER = Path.home() / "code-kamaji-demo"
PORT = 8000

# Older copies, so the newest reports/report.py is the family's mainline
AGES = {Path("archive") / "report.py": timedelta(days=30), Path("backup") / "report_copy.py": timedelta(days=7)}


def main() -> None:
    print("Starting Code Kamaji, this can take a minute on a busy computer...", flush=True)
    if _is_port_used():
        sys.exit(f"Port {PORT} is already in use: stop the other server first (Ctrl+C in its terminal)")
    config_path = prepare_folder(DEMO_FOLDER)
    print(f"Open this folder to watch the files change: {DEMO_FOLDER}", flush=True)

    # Imported here because it's slow, so the messages above show right away
    import uvicorn

    from app.main import create_app

    # No access log: the steps ask for the status again and again, which would bury Code Kamaji's own logs
    uvicorn.run(create_app(config_path), port=PORT, access_log=False)


def prepare_folder(folder: Path, *, ai: bool = True) -> Path:
    """Resets `folder` to the demo files in `scripts/` and an empty `library/`. Returns the config's path.

    Only the AI's answers are kept: they take minutes, so a practice run has them ready for the next one.
    """
    config_path = folder / "config.yaml"
    if folder.exists() and any(folder.iterdir()) and not config_path.exists():
        sys.exit(f"{folder} has files that aren't from this demo: move them first")

    # Emptied, not deleted, so they can stay open in Explorer
    scripts, library = folder / "scripts", folder / "library"
    for subfolder in (scripts, library):
        subfolder.mkdir(parents=True, exist_ok=True)
        _empty(subfolder)
    (folder / "kamaji.log").unlink(missing_ok=True)
    _reset_db(folder / "kamaji.sqlite3")

    shutil.copytree(DEMO_FILES, scripts, dirs_exist_ok=True)
    now = datetime.now(UTC)
    for path in scripts.rglob("*"):
        modified_at = (now - AGES.get(path.relative_to(scripts), timedelta())).timestamp()
        os.utime(path, (modified_at, modified_at))

    config = {
        "watched_folders": [scripts.as_posix()],
        "database_path": (folder / "kamaji.sqlite3").as_posix(),
        "log_path": (folder / "kamaji.log").as_posix(),
        "library_path": library.as_posix(),
        "watcher_batch": {"max_paths": 1000, "quiet_seconds": 1, "max_wait_seconds": 5},
        "ai": {"enabled": ai, "pause_on_battery": False},
    }
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return config_path


def _reset_db(path: Path) -> None:
    if not path.exists():
        return
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DELETE FROM artifacts")
            db.execute("DELETE FROM scan_runs")
            db.execute("DELETE FROM explanations WHERE error IS NOT NULL")
    except sqlite3.DatabaseError:  # unfinished or broken: start over
        for file in path.parent.glob("kamaji.sqlite3*"):
            file.unlink()


def _empty(folder: Path) -> None:
    for path in folder.iterdir():
        if path.is_dir():
            shutil.rmtree(path, onexc=_delete_read_only)
        else:
            path.unlink()


def _delete_read_only(delete, path, error) -> None:
    """Git makes its files read-only, which Windows refuses to delete."""
    if not isinstance(error, PermissionError):
        raise error
    Path(path).chmod(stat.S_IWRITE)
    delete(path)


def _is_port_used() -> bool:
    with socket.socket() as connection:
        connection.settimeout(1)
        return connection.connect_ex(("127.0.0.1", PORT)) == 0


if __name__ == "__main__":
    main()
