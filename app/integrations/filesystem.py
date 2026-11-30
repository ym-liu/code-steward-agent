import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class FileStat:
    size: int
    modified_at: datetime


def walk_files(
    root: Path,
    keep: Callable[[Path, bool], bool],
    on_unreadable: Callable[[Path], None],
) -> Iterator[Path]:
    """Yield every file under `root` that `keep(path, is_folder)` accepts.

    - Folders `keep` rejects are skipped without going inside.
    - Links are never followed.
    - Folders that can't be read go to `on_unreadable`.
    """
    for folder, subfolders, files in root.walk(on_error=lambda error: on_unreadable(Path(error.filename))):
        subfolders[:] = [name for name in subfolders if not _is_link(folder / name) and keep(folder / name, True)]
        for name in files:
            path = folder / name
            if not _is_link(path) and keep(path, False):
                yield path


def stat_file(path: Path) -> FileStat:
    stat = path.stat()
    return FileStat(size=stat.st_size, modified_at=datetime.fromtimestamp(stat.st_mtime, UTC))


def hash_file(path: Path) -> str:
    """SHA-256 of the content, read in chunks."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()
