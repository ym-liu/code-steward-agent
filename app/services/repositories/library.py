from pathlib import Path, PurePosixPath
from uuid import UUID

from app.integrations.filesystem import hash_file
from app.integrations.library import (
    INDEX_PATH,
    copy_if_unchanged,
    list_library_files,
    read_manifest,
    write_manifest,
    write_text,
)
from app.services.errors import InvalidLibraryError
from app.services.models.library import ManifestEntry

MANIFEST_VERSION = 1


class LibraryRepository:
    """Reads and writes the library folder: its files, and the manifest of where they came from."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load_manifest(self) -> dict[PurePosixPath, ManifestEntry]:
        try:
            files = read_manifest(self._path).get("files", {})
            return {PurePosixPath(path): _to_entry(entry) for path, entry in files.items()}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise InvalidLibraryError(f"The library's manifest can't be read: {error}") from error

    def save_manifest(self, manifest: dict[PurePosixPath, ManifestEntry]) -> None:
        files = {path.as_posix(): _to_json(entry) for path, entry in manifest.items()}
        write_manifest(self._path, {"version": MANIFEST_VERSION, "files": files})

    def write_index(self, text: str) -> None:
        write_text(self._path / INDEX_PATH, text)

    def list_files(self) -> set[PurePosixPath]:
        return list_library_files(self._path)

    def find_hash(self, path: PurePosixPath) -> str | None:
        """The library file's hash now. `None` if it's gone."""
        try:
            return hash_file(self._path / path)
        except FileNotFoundError:
            return None

    def exists(self, path: PurePosixPath) -> bool:
        return (self._path / path).exists()

    def copy(self, source: Path, path: PurePosixPath, expected_hash: str) -> bool:
        """Copy `source` into the library, only if it still has `expected_hash`."""
        return copy_if_unchanged(source, self._path / path, expected_hash)


def _to_entry(entry: dict[str, str]) -> ManifestEntry:
    return ManifestEntry(artifact_id=UUID(entry["artifact_id"]), source=Path(entry["source"]), hash=entry["hash"])


def _to_json(entry: ManifestEntry) -> dict[str, str]:
    return {"artifact_id": str(entry.artifact_id), "source": str(entry.source), "hash": entry.hash}
