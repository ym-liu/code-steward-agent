import json
from pathlib import Path, PurePosixPath
from typing import Any

from app.integrations.filesystem import walk_files

MANIFEST_PATH = Path(".kamaji") / "manifest.json"
OWN_FOLDERS = {".git", ".kamaji"}  # git's and Code Kamaji's, not library files


def read_manifest(library: Path) -> dict[str, Any]:
    """The manifest's JSON. Empty if the library has none yet."""
    try:
        text = (library / MANIFEST_PATH).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    return json.loads(text)


def list_library_files(library: Path) -> set[PurePosixPath]:
    """Every file in the library, relative to it, but git's and Code Kamaji's own."""
    if not library.is_dir():
        return set()
    paths = walk_files(library, keep=lambda path, _: path.name not in OWN_FOLDERS, on_unreadable=lambda _: None)
    return {PurePosixPath(path.relative_to(library).as_posix()) for path in paths}
