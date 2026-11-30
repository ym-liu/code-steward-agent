import hashlib
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

from app.services.models.artifact import Artifact, ArtifactStatus
from app.services.models.scan import FoundFile, ScanRun, ScanStatus, ScanTrigger
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.rules.identity import is_modified, match_moves
from app.services.rules.scope import is_in_scope

SAVE_EVERY = 500  # changed artifacts per save, so a long scan shows progress
NOT_DELETED = [ArtifactStatus.ACTIVE, ArtifactStatus.MISSING, ArtifactStatus.UNTRACKED]


class _Batch:
    """Changed artifacts waiting to be saved. Saves on its own every `SAVE_EVERY`."""

    def __init__(self, save: Callable[[list[Artifact]], None]) -> None:
        self._save = save
        self._artifacts: list[Artifact] = []

    def add(self, artifact: Artifact) -> None:
        self._artifacts.append(artifact)
        if len(self._artifacts) >= SAVE_EVERY:
            self.save()

    def save(self) -> None:
        self._save(self._artifacts)
        self._artifacts = []


class Scanner:
    """Full scans: walk every watched folder, compare with the DB, save what changed."""

    def __init__(
        self,
        *,
        artifacts: ArtifactRepository,
        scan_runs: ScanRunRepository,
        watched_folders: list[Path],
        deny_paths: list[Path],
        ignore: list[str],
        max_file_size: int,
    ) -> None:
        self._artifacts = artifacts
        self._scan_runs = scan_runs
        self._watched_folders = watched_folders
        self._deny_paths = deny_paths
        self._ignore = ignore
        self._max_file_size = max_file_size

    def run_full_scan(self, trigger: ScanTrigger, stop: Event | None = None) -> ScanRun:
        """Scan every watched folder. Setting `stop` ends it early, as `interrupted`."""
        stop = stop or Event()
        scan = ScanRun(trigger=trigger, started_at=_now())
        self._scan_runs.save(scan)

        try:
            for root in self._watched_folders:
                if not self._scan_root(root, scan, stop):
                    self._finish(scan, ScanStatus.INTERRUPTED)
                    return scan
        except Exception as error:
            self._finish(scan, ScanStatus.FAILED, str(error))
            raise

        self._finish(scan, ScanStatus.COMPLETED)
        return scan

    def _scan_root(self, root: Path, scan: ScanRun, stop: Event) -> bool:
        """`False` if stopped before the end."""
        known = {artifact.relative_path: artifact for artifact in self._artifacts.list_in_root(root, NOT_DELETED)}
        batch = _Batch(lambda artifacts: self._save(artifacts, scan))

        if not root.is_dir():
            _mark_missing(known.values(), batch)
            batch.save()
            return True

        possible_moves, unreadable_folders = self._walk_root(root, known, scan, batch, stop)

        # Check: Stopped mid-walk. Files not walked yet must not look deleted
        if stop.is_set():
            batch.save()
            return False

        self._sort_not_found(root, list(known.values()), possible_moves, unreadable_folders, scan, batch)
        batch.save()
        return True

    def _walk_root(
        self, root: Path, known: dict[Path, Artifact], scan: ScanRun, batch: _Batch, stop: Event
    ) -> tuple[list[FoundFile], list[Path]]:
        """Compare every file on disk with the DB. Found artifacts are removed from `known`."""
        known_hashes = {artifact.hash for artifact in known.values() if artifact.hash}
        possible_moves: list[FoundFile] = []
        unreadable_folders: list[Path] = []

        for path in self._walk(root, unreadable_folders):
            if stop.is_set():
                break
            artifact = known.pop(path.relative_to(root), None)
            try:
                found = self._read_file(root, path, artifact)
            except OSError as error:
                scan.skipped += 1
                if artifact is not None and artifact.error != str(error):
                    artifact.error = str(error)
                    batch.add(artifact)
                continue

            if found is None:
                scan.skipped += 1  # changed while hashing, the next scan picks it up
            elif artifact is not None:
                if _update(artifact, found, scan):
                    batch.add(artifact)
            elif found.hash in known_hashes:
                possible_moves.append(found)  # can only be told apart from a copy once the walk is done
            else:
                batch.add(_new_artifact(root, found))
                scan.created += 1

        scan.skipped += len(unreadable_folders)
        return possible_moves, unreadable_folders

    def _sort_not_found(
        self,
        root: Path,
        not_found: list[Artifact],
        possible_moves: list[FoundFile],
        unreadable_folders: list[Path],
        scan: ScanRun,
        batch: _Batch,
    ) -> None:
        """Decide what happened to artifacts the walk didn't find: untracked, moved or deleted."""
        vanished: list[Artifact] = []
        for artifact in not_found:
            path = root / artifact.relative_path
            if any(path.is_relative_to(folder) for folder in unreadable_folders):
                continue
            if not path.exists():
                vanished.append(artifact)
            elif artifact.status != ArtifactStatus.UNTRACKED:
                _set_status(artifact, ArtifactStatus.UNTRACKED)
                batch.add(artifact)

        moves = match_moves(vanished, possible_moves)
        for artifact, found in moves:
            _move(artifact, found)
            batch.add(artifact)
            scan.moved += 1

        moved_paths = {found.relative_path for _, found in moves}
        for found in possible_moves:
            if found.relative_path not in moved_paths:
                batch.add(_new_artifact(root, found))
                scan.created += 1

        moved_ids = {artifact.id for artifact, _ in moves}
        for artifact in vanished:
            if artifact.id not in moved_ids:
                _set_status(artifact, ArtifactStatus.DELETED)
                batch.add(artifact)
                scan.deleted += 1

    def _walk(self, root: Path, unreadable_folders: list[Path]) -> Iterator[Path]:
        """Yield files in scope. Skips links, and folders out of scope without going inside."""
        for folder, subfolders, files in root.walk(
            on_error=lambda error: unreadable_folders.append(Path(error.filename))
        ):
            subfolders[:] = [
                name for name in subfolders if not _is_link(folder / name) and self._is_in_scope(folder / name, True)
            ]
            for name in files:
                path = folder / name
                if not _is_link(path) and self._is_in_scope(path, False):
                    yield path

    def _read_file(self, root: Path, path: Path, artifact: Artifact | None) -> FoundFile | None:
        """Stat the file, hash it if it's new or changed. `None` if it changed while hashing."""
        before = path.stat()
        size = before.st_size
        modified_at = datetime.fromtimestamp(before.st_mtime, UTC)
        relative_path = path.relative_to(root)

        # Check: Unchanged, no need to hash again
        if artifact is not None and (artifact.size, artifact.modified_at) == (size, modified_at):
            return FoundFile(relative_path=relative_path, size=size, modified_at=modified_at, hash=artifact.hash)

        file_hash = self._hash(path, size)
        after = path.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            return None
        return FoundFile(relative_path=relative_path, size=size, modified_at=modified_at, hash=file_hash)

    def _hash(self, path: Path, size: int) -> str | None:
        if size > self._max_file_size:
            return None
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def _is_in_scope(self, path: Path, is_folder: bool) -> bool:
        return is_in_scope(path, self._watched_folders, self._deny_paths, self._ignore, is_folder=is_folder)

    def _save(self, artifacts: list[Artifact], scan: ScanRun) -> None:
        self._artifacts.save_all(artifacts)
        self._scan_runs.save(scan)

    def _finish(self, scan: ScanRun, status: ScanStatus, error: str | None = None) -> None:
        scan.status = status
        scan.error = error
        scan.finished_at = _now()
        self._scan_runs.save(scan)


def _update(artifact: Artifact, found: FoundFile, scan: ScanRun) -> bool:
    """Apply what the scan found to a known artifact. `True` if anything changed."""
    changed = False

    if artifact.status != ArtifactStatus.ACTIVE:
        _set_status(artifact, ArtifactStatus.ACTIVE)
        changed = True

    if (artifact.size, artifact.modified_at) != (found.size, found.modified_at):
        if is_modified(artifact, found):
            scan.modified += 1
        artifact.size = found.size
        artifact.modified_at = found.modified_at
        artifact.hash = found.hash
        changed = True

    if artifact.error is not None:
        artifact.error = None
        changed = True

    return changed


def _mark_missing(artifacts: Iterable[Artifact], batch: _Batch) -> None:
    for artifact in artifacts:
        if artifact.status == ArtifactStatus.ACTIVE:
            _set_status(artifact, ArtifactStatus.MISSING)
            batch.add(artifact)


def _move(artifact: Artifact, found: FoundFile) -> None:
    artifact.relative_path = found.relative_path
    artifact.size = found.size
    artifact.modified_at = found.modified_at
    artifact.error = None
    if artifact.status != ArtifactStatus.ACTIVE:
        _set_status(artifact, ArtifactStatus.ACTIVE)


def _new_artifact(root: Path, found: FoundFile) -> Artifact:
    now = _now()
    return Artifact(
        root=root,
        relative_path=found.relative_path,
        size=found.size,
        modified_at=found.modified_at,
        hash=found.hash,
        status_changed_at=now,
        first_seen=now,
    )


def _set_status(artifact: Artifact, status: ArtifactStatus) -> None:
    artifact.status = status
    artifact.status_changed_at = _now()


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _now() -> datetime:
    return datetime.now(UTC)
