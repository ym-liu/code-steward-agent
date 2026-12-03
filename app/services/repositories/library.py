from pathlib import Path, PurePosixPath
from uuid import UUID

from app.integrations.filesystem import hash_file
from app.integrations.library import list_library_files, read_manifest
from app.services.errors import InvalidLibraryError
from app.services.models.library import ManifestEntry


class LibraryRepository:
    """Reads the library folder: which files it has, and where they came from."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load_manifest(self) -> dict[PurePosixPath, ManifestEntry]:
        try:
            files = read_manifest(self._path).get("files", {})
            return {PurePosixPath(path): _to_entry(entry) for path, entry in files.items()}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise InvalidLibraryError(f"The library's manifest can't be read: {error}") from error

    def list_files(self) -> set[PurePosixPath]:
        return list_library_files(self._path)

    def find_hash(self, path: PurePosixPath) -> str | None:
        """The library file's hash now. `None` if it's gone."""
        try:
            return hash_file(self._path / path)
        except FileNotFoundError:
            return None


def _to_entry(entry: dict[str, str]) -> ManifestEntry:
    return ManifestEntry(artifact_id=UUID(entry["artifact_id"]), source=Path(entry["source"]), hash=entry["hash"])
