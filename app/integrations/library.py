import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from typing import Any

from app.integrations.filesystem import walk_files

MANIFEST_PATH = PurePosixPath(".kamaji/manifest.json")
INDEX_PATH = PurePosixPath("INDEX.md")
OWN_FOLDERS = {".git", ".kamaji"}  # git's and Code Kamaji's, not library files
TEMP_SUFFIX = ".kamaji-tmp"  # half-written files, left only by a crash
CHUNK_SIZE = 1024 * 1024


def read_manifest(library: Path) -> dict[str, Any]:
    """The manifest's JSON. Empty if the library has none yet."""
    try:
        text = (library / MANIFEST_PATH).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    return json.loads(text)


def write_manifest(library: Path, data: dict[str, Any]) -> None:
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"  # sorted, so git diffs show only real changes
    write_text(library / MANIFEST_PATH, text)


def list_library_files(library: Path) -> set[PurePosixPath]:
    """Every file in the library, relative to it, but git's and Code Kamaji's own."""
    if not library.is_dir():
        return set()

    def keep(path: Path, _is_folder: bool) -> bool:
        return path.name not in OWN_FOLDERS and not path.name.endswith(TEMP_SUFFIX)

    paths = walk_files(library, keep=keep, on_unreadable=lambda _: None)
    return {PurePosixPath(path.relative_to(library).as_posix()) for path in paths} - {INDEX_PATH}


def write_text(path: Path, text: str) -> None:
    """Write through a temp file, so a crash leaves the old file or the new one, never half of one."""
    temp = _temp_path(path)
    with temp.open("w", encoding="utf-8", newline="\n") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    temp.replace(path)


def copy_if_unchanged(source: Path, target: Path, expected_hash: str) -> bool:
    """Copy `source` to `target` like `write_text`, only if its content still has `expected_hash`.

    `False`, and `target` untouched, if it changed. Links are never followed.
    """
    if source.is_symlink() or source.is_junction():
        raise OSError(f"{source} became a link")
    temp = _temp_path(target)
    digest = hashlib.sha256()
    try:
        with source.open("rb") as reader, temp.open("wb") as writer:
            while chunk := reader.read(CHUNK_SIZE):
                digest.update(chunk)
                writer.write(chunk)
            writer.flush()
            os.fsync(writer.fileno())
        if digest.hexdigest() != expected_hash:
            temp.unlink()
            return False
        temp.replace(target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return True


def _temp_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.with_name(f".{path.name}{TEMP_SUFFIX}")
