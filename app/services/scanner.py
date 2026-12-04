from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

from app.integrations.filesystem import FileStat, hash_file, is_gone, read_head, stat_file, walk_files
from app.services.models.artifact import NOT_DELETED, Artifact, ArtifactStatus
from app.services.models.scan import FoundFile, ScanCounts, ScanRun, ScanStatus, ScanTrigger
from app.services.models.settings import Settings
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.rules.classify import CLASSIFIER_VERSION, HEAD_SIZE, classify
from app.services.rules.families import fingerprint
from app.services.rules.identity import is_modified, match_moves
from app.services.rules.lifecycle import apply_found, move, new_artifact, set_classification, set_status
from app.services.rules.scope import is_in_scope

SAVE_EVERY = 500  # changed artifacts per save, so a long scan shows progress

# A rename split over two watcher batches marks the old path deleted, then finds the new one: still a move
RENAME_WINDOW = timedelta(minutes=5)


class _SaveBuffer:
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
    """Walks watched folders, or paths inside them, compares with the DB and saves what changed."""

    def __init__(self, *, artifacts: ArtifactRepository, scan_runs: ScanRunRepository, settings: Settings) -> None:
        self._artifacts = artifacts
        self._scan_runs = scan_runs
        self._settings = settings
        self._running: ScanRun | None = None  # read by the API thread, which only copies it

    def use_settings(self, settings: Settings) -> None:
        """Only between scans: a running scan would mix old and new settings."""
        self._settings = settings

    def interrupt_leftover_runs(self) -> None:
        """Runs still marked running were cut off by a crash, since only one scan runs at a time."""
        for scan in self._scan_runs.list_with_status(ScanStatus.RUNNING):
            scan.status = ScanStatus.INTERRUPTED
            self._scan_runs.save(scan)

    def run_scan(self, trigger: ScanTrigger, paths: list[Path] | None = None, stop: Event | None = None) -> ScanRun:
        """Scan `paths`, or every watched folder if `None`, and save the run. `stop` ends it as `interrupted`."""
        scan = ScanRun(trigger=trigger, started_at=datetime.now(UTC))
        self._scan_runs.save(scan)

        self._running = scan
        try:
            completed = self._scan(paths, scan, stop or Event(), lambda artifacts: self._save(artifacts, scan))
        except Exception as error:
            self._finish(scan, ScanStatus.FAILED, str(error))
            raise
        finally:
            self._running = None

        self._finish(scan, ScanStatus.COMPLETED if completed else ScanStatus.INTERRUPTED)
        return scan

    def running_scan(self) -> ScanRun | None:
        """The scan running now, with its counts so far."""
        scan = self._running
        return None if scan is None else replace(scan)

    def check_changes(self, paths: list[Path], stop: Event | None = None) -> ScanCounts | None:
        """Scan the paths of a watcher batch. Like `run_scan`, but no run is saved: batches are too many to keep.

        `None` if `stop` ended it early.
        """
        counts = ScanCounts()
        completed = self._scan(paths, counts, stop or Event(), self._artifacts.save_all)
        return counts if completed else None

    def find_out_of_scope(self, paths: list[Path]) -> list[Path]:
        return [path for path in paths if not self.is_in_scope(path, path.is_dir())]

    def _create(self, root: Path, found: FoundFile) -> Artifact:
        artifact = new_artifact(root, found)
        self._classify(root / found.relative_path, artifact)
        return artifact

    def _classify(self, path: Path, artifact: Artifact) -> bool:
        """Classify from the file's first bytes. `False` if it can't be read: the next scan tries again."""
        try:
            head = read_head(path, HEAD_SIZE)
        except OSError:
            return False
        set_classification(artifact, classify(path, head))
        artifact.fingerprint = fingerprint(head)
        return True

    def is_in_scope(self, path: Path, is_folder: bool) -> bool:
        """With the current settings. Also filters the watcher's events."""
        settings = self._settings
        return is_in_scope(path, settings.watched_folders, settings.deny_paths, settings.ignore, is_folder=is_folder)

    def untrack_folders(self, folders: list[Path]) -> None:
        """Artifacts in folders that aren't watched anymore become untracked. Deleted ones stay deleted."""
        for folder in folders:
            artifacts = self._artifacts.list_in_root(folder, [ArtifactStatus.ACTIVE, ArtifactStatus.MISSING])
            for artifact in artifacts:
                set_status(artifact, ArtifactStatus.UNTRACKED)
            self._artifacts.save_all(artifacts)

    def _group_by_root(self, paths: list[Path] | None) -> dict[Path, list[Path]]:
        """Which paths to walk in each watched folder.

        A full scan, or a path above a watched folder, walks the whole folder.
        """
        if paths is None:
            return {root: [root] for root in self._settings.watched_folders}

        groups = {}
        for root in self._settings.watched_folders:
            if any(root.is_relative_to(path) for path in paths):
                groups[root] = [root]
                continue
            inside = [path for path in paths if path.is_relative_to(root)]
            if inside:
                groups[root] = _drop_nested(inside)
        return groups

    def _scan(
        self, paths: list[Path] | None, counts: ScanCounts, stop: Event, save: Callable[[list[Artifact]], None]
    ) -> bool:
        """Scan root by root, adding up the changes in `counts`. `False` if stopped."""
        for root, targets in self._group_by_root(paths).items():
            if not self._scan_root(root, targets, counts, stop, _SaveBuffer(save)):
                return False
        return True

    def _scan_root(self, root: Path, targets: list[Path], counts: ScanCounts, stop: Event, buffer: _SaveBuffer) -> bool:
        """Scan `targets` inside `root`. Only artifacts under them can be judged. `False` if stopped."""
        artifacts = self._artifacts.list_under(root, targets, NOT_DELETED)
        known = {artifact.relative_path: artifact for artifact in artifacts}
        recently_deleted = self._artifacts.list_deleted_since(root, datetime.now(UTC) - RENAME_WINDOW)

        if not root.is_dir():
            _mark_missing(known.values(), buffer)
            buffer.save()
            return True

        possible_moves, unreadable_folders = self._walk_root(
            root, targets, known, recently_deleted, counts, buffer, stop
        )

        # Stopped mid-walk: files not walked yet must not look deleted
        if stop.is_set():
            buffer.save()
            return False

        not_found = list(known.values())
        self._sort_not_found(root, not_found, recently_deleted, possible_moves, unreadable_folders, counts, buffer)
        buffer.save()
        return True

    def _walk_root(
        self,
        root: Path,
        targets: list[Path],
        known: dict[Path, Artifact],
        recently_deleted: list[Artifact],
        counts: ScanCounts,
        buffer: _SaveBuffer,
        stop: Event,
    ) -> tuple[list[FoundFile], list[Path]]:
        """Compare every file under `targets` with the DB. Found artifacts are removed from `known`."""
        could_move = [*known.values(), *recently_deleted]
        known_hashes = {artifact.hash for artifact in could_move if artifact.hash}
        known_file_ids = {artifact.file_id for artifact in could_move if artifact.file_id}
        possible_moves: list[FoundFile] = []
        unreadable_folders: list[Path] = []

        for path in self._walk_targets(targets, unreadable_folders):
            if stop.is_set():
                break
            artifact = known.pop(path.relative_to(root), None)
            try:
                found = self._read_file(root, path, artifact)
            except OSError as error:
                counts.skipped += 1
                if artifact is not None and artifact.error != str(error):
                    artifact.error = str(error)
                    buffer.add(artifact)
                continue

            if found is None:
                counts.skipped += 1  # changed while hashing, the next scan picks it up
            elif artifact is not None:
                modified = is_modified(artifact, found)
                counts.modified += modified
                changed = apply_found(artifact, found)
                if modified or artifact.classifier_version != CLASSIFIER_VERSION:
                    changed = self._classify(path, artifact) or changed
                if changed:
                    buffer.add(artifact)
            elif found.hash in known_hashes or found.file_id in known_file_ids:
                possible_moves.append(found)  # can only be told apart from a copy once the walk is done
            else:
                buffer.add(self._create(root, found))
                counts.created += 1

        counts.skipped += len(unreadable_folders)
        return possible_moves, unreadable_folders

    def _sort_not_found(
        self,
        root: Path,
        not_found: list[Artifact],
        recently_deleted: list[Artifact],
        possible_moves: list[FoundFile],
        unreadable_folders: list[Path],
        counts: ScanCounts,
        buffer: _SaveBuffer,
    ) -> None:
        """Decide what happened to artifacts the walk didn't find: untracked, moved or deleted."""
        vanished: list[Artifact] = []
        for artifact in not_found:
            path = root / artifact.relative_path
            if _is_under_any(path, unreadable_folders):
                continue
            if is_gone(path):
                vanished.append(artifact)
            elif artifact.status != ArtifactStatus.UNTRACKED:
                set_status(artifact, ArtifactStatus.UNTRACKED)
                buffer.add(artifact)

        moves = match_moves([*recently_deleted, *vanished], possible_moves)  # by hash, the last ones win ties
        for artifact, found in moves:
            move(artifact, found)
            self._classify(root / found.relative_path, artifact)  # the new name can change the kind
            buffer.add(artifact)
            counts.moved += 1

        moved_paths = {found.relative_path for _, found in moves}
        for found in possible_moves:
            if found.relative_path not in moved_paths:
                buffer.add(self._create(root, found))
                counts.created += 1

        moved_ids = {artifact.id for artifact, _ in moves}
        for artifact in vanished:
            if artifact.id not in moved_ids:
                set_status(artifact, ArtifactStatus.DELETED)
                buffer.add(artifact)
                counts.deleted += 1

    def _walk_targets(self, targets: list[Path], unreadable_folders: list[Path]) -> Iterator[Path]:
        for target in targets:
            if not is_gone(target):
                yield from walk_files(target, self.is_in_scope, unreadable_folders.append)

    def _read_file(self, root: Path, path: Path, artifact: Artifact | None) -> FoundFile | None:
        """Stat the file, hash it if it's new or changed. `None` if it changed while hashing."""
        before = stat_file(path)
        relative_path = path.relative_to(root)
        can_hash = before.size <= self._settings.max_file_size

        # Unchanged, no need to hash again. Unless it had no hash and now fits under the size limit
        if artifact is not None and _is_unchanged(artifact, before) and (artifact.hash is not None or not can_hash):
            return _found(relative_path, before, artifact.hash)

        file_hash = hash_file(path) if can_hash else None
        if stat_file(path) != before:
            return None
        return _found(relative_path, before, file_hash)

    def _save(self, artifacts: list[Artifact], scan: ScanRun) -> None:
        self._artifacts.save_all(artifacts)
        self._scan_runs.save(scan)

    def _finish(self, scan: ScanRun, status: ScanStatus, error: str | None = None) -> None:
        scan.status = status
        scan.error = error
        scan.finished_at = datetime.now(UTC)
        self._scan_runs.save(scan)


def _mark_missing(artifacts: Iterable[Artifact], buffer: _SaveBuffer) -> None:
    for artifact in artifacts:
        if artifact.status == ArtifactStatus.ACTIVE:
            set_status(artifact, ArtifactStatus.MISSING)
            buffer.add(artifact)


def _drop_nested(paths: list[Path]) -> list[Path]:
    """Keep only the outermost paths, so nothing is walked twice."""
    return [path for path in paths if not any(path != other and path.is_relative_to(other) for other in paths)]


def _is_under_any(path: Path, folders: list[Path]) -> bool:
    return any(path.is_relative_to(folder) for folder in folders)


def _found(relative_path: Path, stat: FileStat, file_hash: str | None) -> FoundFile:
    return FoundFile(
        relative_path=relative_path,
        size=stat.size,
        modified_at=stat.modified_at,
        hash=file_hash,
        file_id=stat.file_id,
    )


def _is_unchanged(artifact: Artifact, stat: FileStat) -> bool:
    return (artifact.size, artifact.modified_at) == (stat.size, stat.modified_at)
