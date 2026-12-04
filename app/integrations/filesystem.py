import glob
import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class FileStat:
    size: int
    modified_at: datetime
    file_id: str | None  # stays the same through renames on the same drive. None if the drive has none


def walk_files(
    root: Path,
    keep: Callable[[Path, bool], bool],
    on_unreadable: Callable[[Path], None],
) -> Iterator[Path]:
    """Yield every file under `root` that `keep(path, is_folder)` accepts.

    - `root` can also be a single file.
    - Folders `keep` rejects are skipped without going inside.
    - Links are never followed.
    - Folders that can't be read go to `on_unreadable`.
    """
    if root.is_file():
        if not _is_link(root) and keep(root, False):
            yield root
        return

    for folder, subfolders, files in root.walk(on_error=lambda error: on_unreadable(Path(error.filename))):
        subfolders[:] = [name for name in subfolders if not _is_link(folder / name) and keep(folder / name, True)]
        for name in files:
            path = folder / name
            if not _is_link(path) and keep(path, False):
                yield path


def is_gone(path: Path) -> bool:
    """`True` only if the path doesn't exist. A path that can't be read, e.g. permission denied, isn't gone."""
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def stat_file(path: Path) -> FileStat:
    stat = path.stat()
    file_id = f"{stat.st_dev}:{stat.st_ino}" if stat.st_ino else None
    return FileStat(size=stat.st_size, modified_at=datetime.fromtimestamp(stat.st_mtime, UTC), file_id=file_id)


def read_head(path: Path, size: int) -> bytes:
    """The first `size` bytes, or the whole file if it's smaller."""
    with path.open("rb") as file:
        return file.read(size)


def hash_file(path: Path) -> str:
    """SHA-256 of the content, read in chunks."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def total_size(path: Path) -> int:
    """Bytes of `path` and the files next to it named like it, e.g. a DB's -wal file or old logs. 0 if none."""
    if not path.parent.is_dir():
        return 0
    return sum(file.stat().st_size for file in path.parent.glob(glob.escape(path.name) + "*") if file.is_file())


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()
