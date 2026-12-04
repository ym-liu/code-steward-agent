import hashlib
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest

from app.integrations.filesystem import walk_files
from app.services.models.artifact import ArtifactKind, ArtifactStatus
from app.services.models.scan import ScanRun, ScanStatus, ScanTrigger
from app.services.models.settings import BatchLimits, Settings
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.scan_runs import ScanRunRepository
from app.services.rules.classify import CLASSIFIER_VERSION
from app.services.scanner import Scanner


@pytest.fixture
def artifacts(engine):
    return ArtifactRepository(engine)


@pytest.fixture
def scan_runs(engine):
    return ScanRunRepository(engine)


@pytest.fixture
def scanner(artifacts, scan_runs, watched):
    return make_scanner(artifacts, scan_runs, watched)


def make_scanner(artifacts, scan_runs, watched, ignore=(".git/",), max_file_size=1000):
    return Scanner(artifacts=artifacts, scan_runs=scan_runs, settings=make_settings(watched, ignore, max_file_size))


def make_settings(watched, ignore=(".git/",), max_file_size=1000):
    return Settings(
        watched_folders=[watched],
        deny_paths=[],
        library_path=watched.parent / "library",
        ignore=list(ignore),
        max_file_size=max_file_size,
        full_scan_interval=timedelta(days=30),
        watcher_batch=BatchLimits(max_paths=100, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=5)),
    )


def write(path, text="print('hi')"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def by_path(artifacts):
    return {artifact.relative_path.as_posix(): artifact for artifact in artifacts.list_all()}


def scan(scanner):
    return scanner.run_scan(ScanTrigger.MANUAL)


# New files


def test_new_files_become_artifacts(scanner, artifacts, watched):
    write(watched / "backup.py", "print('backup')")
    write(watched / "tools" / "deploy.sh")

    run = scan(scanner)

    found = by_path(artifacts)
    assert found.keys() == {"backup.py", "tools/deploy.sh"}
    assert found["backup.py"].hash == hashlib.sha256(b"print('backup')").hexdigest()
    assert found["backup.py"].status == ArtifactStatus.ACTIVE
    assert run.created == 2


def test_file_over_size_limit_is_tracked_without_hash(artifacts, scan_runs, watched):
    write(watched / "big.bin", "x" * 2000)

    scan(make_scanner(artifacts, scan_runs, watched, max_file_size=1000))

    assert by_path(artifacts)["big.bin"].hash is None


def test_raised_size_limit_hashes_unchanged_big_files(scanner, artifacts, watched):
    write(watched / "big.bin", "x" * 2000)
    scan(scanner)

    scanner.use_settings(make_settings(watched, max_file_size=5000))
    scan(scanner)

    assert by_path(artifacts)["big.bin"].hash is not None


def test_ignored_folder_is_skipped(scanner, artifacts, watched):
    write(watched / "backup.py")
    write(watched / ".git" / "config")

    scan(scanner)

    assert by_path(artifacts).keys() == {"backup.py"}


# Known files


def test_second_scan_without_changes_changes_nothing(scanner, artifacts, watched):
    write(watched / "backup.py")
    scan(scanner)
    before = by_path(artifacts)

    run = scan(scanner)

    assert by_path(artifacts) == before
    assert (run.created, run.modified, run.moved, run.deleted) == (0, 0, 0, 0)


def test_modified_file_keeps_its_id(scanner, artifacts, watched):
    path = write(watched / "backup.py", "v1")
    scan(scanner)
    original = by_path(artifacts)["backup.py"]

    write(path, "version 2")
    run = scan(scanner)

    updated = by_path(artifacts)["backup.py"]
    assert updated.id == original.id
    assert updated.hash == hashlib.sha256(b"version 2").hexdigest()
    assert run.modified == 1


def test_touched_file_is_not_modified(scanner, artifacts, watched):
    path = write(watched / "backup.py")
    scan(scanner)
    os.utime(path, (1_000_000_000, 1_000_000_000))

    run = scan(scanner)

    assert run.modified == 0
    assert by_path(artifacts)["backup.py"].modified_at.year == 2001


def test_renamed_file_keeps_its_id(scanner, artifacts, watched):
    path = write(watched / "backup.py", "unique content")
    scan(scanner)
    original = by_path(artifacts)["backup.py"]

    (watched / "tools").mkdir()
    path.rename(watched / "tools" / "backup_v2.py")
    run = scan(scanner)

    found = by_path(artifacts)
    assert found.keys() == {"tools/backup_v2.py"}
    assert found["tools/backup_v2.py"].id == original.id
    assert (run.moved, run.created, run.deleted) == (1, 0, 0)


def test_file_renamed_and_edited_keeps_its_id(scanner, artifacts, watched):
    path = write(watched / "backup.py", "v1")
    scan(scanner)
    original = by_path(artifacts)["backup.py"]

    renamed = path.rename(watched / "backup_v2.py")
    renamed.write_text("v2", encoding="utf-8")  # writes in place, so the file ID stays
    run = scan(scanner)

    found = by_path(artifacts)
    assert found.keys() == {"backup_v2.py"}
    assert found["backup_v2.py"].id == original.id
    assert found["backup_v2.py"].hash != original.hash
    assert (run.moved, run.created, run.deleted) == (1, 0, 0)


def test_renamed_file_too_big_to_hash_keeps_its_id(scanner, artifacts, watched):
    path = write(watched / "data.py", "x" * 2000)
    scan(scanner)
    original = by_path(artifacts)["data.py"]

    path.rename(watched / "data_old.py")
    scan(scanner)

    assert by_path(artifacts)["data_old.py"].id == original.id


def test_file_saved_by_replacing_it_gets_its_new_file_id(scanner, artifacts, watched):
    path = write(watched / "backup.py", "v1")
    scan(scanner)
    old_id = by_path(artifacts)["backup.py"].file_id

    write(watched / "backup.tmp", "v2").replace(path)
    scan(scanner)

    assert by_path(artifacts)["backup.py"].file_id not in (None, old_id)


def test_copied_file_is_new(scanner, artifacts, watched):
    write(watched / "backup.py", "same content")
    scan(scanner)

    write(watched / "backup_copy.py", "same content")
    run = scan(scanner)

    assert by_path(artifacts).keys() == {"backup.py", "backup_copy.py"}
    assert (run.created, run.moved) == (1, 0)


def test_deleted_file_is_marked_deleted(scanner, artifacts, watched):
    path = write(watched / "backup.py")
    scan(scanner)

    path.unlink()
    run = scan(scanner)

    assert by_path(artifacts)["backup.py"].status == ArtifactStatus.DELETED
    assert run.deleted == 1


def test_newly_ignored_file_is_untracked(artifacts, scan_runs, watched):
    write(watched / "build" / "out.py")
    scan(make_scanner(artifacts, scan_runs, watched, ignore=[]))

    scan(make_scanner(artifacts, scan_runs, watched, ignore=["build/"]))

    assert by_path(artifacts)["build/out.py"].status == ArtifactStatus.UNTRACKED


def test_unreadable_folder_keeps_its_artifacts(scanner, artifacts, watched, monkeypatch):
    write(watched / "private" / "key.py")
    scan(scanner)

    def walk_with_error(root, keep, on_unreadable):
        on_unreadable(watched / "private")
        return iter([])

    monkeypatch.setattr("app.services.scanner.walk_files", walk_with_error)
    run = scan(scanner)

    assert by_path(artifacts)["private/key.py"].status == ArtifactStatus.ACTIVE
    assert (run.deleted, run.skipped) == (0, 1)


# Watched folder unavailable


def test_unavailable_folder_marks_artifacts_missing(scanner, artifacts, watched):
    write(watched / "backup.py")
    scan(scanner)
    watched.rename(watched.with_name("unplugged"))

    scan(scanner)

    assert by_path(artifacts)["backup.py"].status == ArtifactStatus.MISSING


def test_folder_back_makes_artifacts_active_again(scanner, artifacts, watched):
    write(watched / "backup.py")
    scan(scanner)
    unplugged = watched.rename(watched.with_name("unplugged"))
    scan(scanner)

    unplugged.rename(watched)
    scan(scanner)

    assert by_path(artifacts)["backup.py"].status == ArtifactStatus.ACTIVE


def test_changes_are_saved_in_batches(scanner, artifacts, watched, monkeypatch):
    for number in range(5):
        write(watched / f"script_{number}.py", f"print({number})")
    batch_sizes = []
    save_all = artifacts.save_all
    monkeypatch.setattr("app.services.scanner.SAVE_EVERY", 2)
    monkeypatch.setattr(artifacts, "save_all", lambda batch: (batch_sizes.append(len(batch)), save_all(batch)))

    scan(scanner)

    assert batch_sizes == [2, 2, 1]
    assert len(artifacts.list_all()) == 5


# Path scans


def scan_paths(scanner, *paths):
    return scanner.run_scan(ScanTrigger.MANUAL, list(paths))


def test_path_scan_only_judges_its_paths(scanner, artifacts, watched):
    write(watched / "tools" / "deploy.sh")
    other = write(watched / "other" / "notes.py")
    scan(scanner)
    other.unlink()

    run = scan_paths(scanner, watched / "tools")

    assert by_path(artifacts)["other/notes.py"].status == ArtifactStatus.ACTIVE
    assert run.deleted == 0


def test_path_scan_of_deleted_folder_deletes_what_was_inside(scanner, watched):
    write(watched / "old" / "a.py")
    write(watched / "old" / "b.py")
    scan(scanner)
    for path in (watched / "old").iterdir():
        path.unlink()
    (watched / "old").rmdir()

    run = scan_paths(scanner, watched / "old")

    assert run.deleted == 2


def test_path_scan_of_new_file_creates_it(scanner, artifacts, watched):
    path = write(watched / "backup.py")

    run = scan_paths(scanner, path)

    assert by_path(artifacts).keys() == {"backup.py"}
    assert run.created == 1


def test_move_between_scanned_paths_keeps_the_id(scanner, artifacts, watched):
    old = write(watched / "old" / "backup.py", "unique content")
    scan(scanner)
    original = by_path(artifacts)["old/backup.py"]
    (watched / "new").mkdir()
    old.rename(watched / "new" / "backup.py")

    run = scan_paths(scanner, watched / "old", watched / "new")

    assert by_path(artifacts)["new/backup.py"].id == original.id
    assert run.moved == 1


def test_nested_paths_are_walked_once(scanner, artifacts, watched):
    path = write(watched / "tools" / "deploy.sh")

    run = scan_paths(scanner, watched / "tools", path)

    assert run.created == 1
    assert len(artifacts.list_all()) == 1


def test_path_above_the_watched_folder_scans_all_of_it(scanner, artifacts, watched):
    write(watched / "tools" / "deploy.sh")

    run = scan_paths(scanner, watched.parent)

    assert by_path(artifacts).keys() == {"tools/deploy.sh"}
    assert run.created == 1


def test_find_out_of_scope_names_bad_paths(scanner, watched, tmp_path):
    ignored = watched / ".git"
    ignored.mkdir()
    outside = tmp_path / "elsewhere.py"

    assert scanner.find_out_of_scope([watched / "backup.py", ignored, outside]) == [ignored, outside]


# Classification


def test_new_file_is_classified(scanner, artifacts, watched):
    write(watched / "train.py", "if __name__ == '__main__':\n    print('hi')\n")

    scan(scanner)

    artifact = by_path(artifacts)["train.py"]
    assert (artifact.kind, artifact.language) == (ArtifactKind.SCRIPT, "Python")
    assert artifact.classifier_version == CLASSIFIER_VERSION
    assert artifact.fingerprint is not None


def test_modified_file_is_classified_again(scanner, artifacts, watched):
    path = write(watched / "tool.py", "def add(a, b):\n    return a + b\n")
    scan(scanner)
    write(path, "PASSWORD = 'hunter2hunter2'\n")
    os.utime(path, (1, 1))  # a new modified_at, so it isn't skipped as unchanged

    scan(scanner)

    assert by_path(artifacts)["tool.py"].sensitive_reason == "contains a password or key"


def test_file_classified_by_older_rules_is_classified_again(scanner, artifacts, watched):
    write(watched / "notes.md", "# Notes\n")
    scan(scanner)
    artifact = by_path(artifacts)["notes.md"]
    artifact.classifier_version = 0
    artifacts.save(artifact)

    scan(scanner)

    assert by_path(artifacts)["notes.md"].classifier_version == CLASSIFIER_VERSION


def test_renamed_file_gets_the_kind_of_its_new_name(scanner, artifacts, watched):
    old = write(watched / "notes.txt", "unique notes")
    scan(scanner)
    old.rename(watched / "settings.yaml")

    scan(scanner)

    assert by_path(artifacts)["settings.yaml"].kind == ArtifactKind.CONFIG


# Watcher batches


def test_running_scan_shows_its_counts_so_far(scanner, watched, monkeypatch):
    write(watched / "backup.py")
    seen = []
    save = scanner._save

    def save_and_look(artifacts, scan_run):
        seen.append(scanner.running_scan())
        save(artifacts, scan_run)

    monkeypatch.setattr(scanner, "_save", save_and_look)
    scan(scanner)

    assert (seen[0].status, seen[0].created) == (ScanStatus.RUNNING, 1)
    assert scanner.running_scan() is None


def test_watcher_batch_saves_changes_but_not_a_scan_run(scanner, artifacts, scan_runs, watched):
    path = write(watched / "backup.py")

    counts = scanner.check_changes([path])

    assert by_path(artifacts).keys() == {"backup.py"}
    assert counts.created == 1
    assert scan_runs.list_with_status(ScanStatus.COMPLETED) == []


def test_rename_split_over_two_batches_is_a_move(scanner, artifacts, watched):
    path = write(watched / "backup.py", "v1")
    scan(scanner)
    original = by_path(artifacts)["backup.py"]
    renamed = path.rename(watched / "backup_v2.py")

    scanner.check_changes([path])
    counts = scanner.check_changes([renamed])

    assert (counts.moved, counts.created) == (1, 0)
    [artifact] = artifacts.list_all()
    assert (artifact.id, artifact.relative_path.name, artifact.status) == (original.id, "backup_v2.py", "active")


def test_file_deleted_long_ago_is_not_brought_back(scanner, artifacts, watched):
    path = write(watched / "backup.py", "v1")
    scan(scanner)
    path.unlink()
    scan(scanner)
    [deleted] = artifacts.list_all()
    artifacts.save(replace(deleted, status_changed_at=deleted.status_changed_at - timedelta(days=1)))

    write(watched / "backup_v2.py", "v1")
    run = scan(scanner)

    assert (run.moved, run.created) == (0, 1)


def test_stopped_watcher_batch_returns_none(scanner, watched):
    stop = Event()
    stop.set()

    assert scanner.check_changes([write(watched / "backup.py")], stop) is None


# Untracking removed folders


def test_untracked_folder_keeps_deleted_artifacts_deleted(scanner, artifacts, watched):
    write(watched / "kept.py")
    gone = write(watched / "gone.py")
    scan(scanner)
    gone.unlink()
    scan(scanner)

    scanner.untrack_folders([watched])

    statuses = {path: artifact.status for path, artifact in by_path(artifacts).items()}
    assert statuses == {"kept.py": ArtifactStatus.UNTRACKED, "gone.py": ArtifactStatus.DELETED}


# Stopping


def test_stop_before_start_interrupts_the_scan(scanner, artifacts, watched):
    write(watched / "backup.py")
    stop = Event()
    stop.set()

    run = scanner.run_scan(ScanTrigger.MANUAL, stop=stop)

    assert run.status == ScanStatus.INTERRUPTED
    assert by_path(artifacts) == {}


def test_stopped_scan_deletes_nothing(scanner, artifacts, watched, monkeypatch):
    for name in ["a.py", "b.py", "c.py"]:
        write(watched / name)
    scan(scanner)
    stop = Event()

    def walk_then_stop(root, keep, on_unreadable):
        for number, path in enumerate(walk_files(root, keep, on_unreadable)):
            if number == 1:
                stop.set()
            yield path

    monkeypatch.setattr("app.services.scanner.walk_files", walk_then_stop)
    run = scanner.run_scan(ScanTrigger.MANUAL, stop=stop)

    assert run.status == ScanStatus.INTERRUPTED
    assert run.deleted == 0
    assert {artifact.status for artifact in artifacts.list_all()} == {ArtifactStatus.ACTIVE}


# Scan runs


def test_scan_run_is_saved_as_completed(scanner, scan_runs, watched):
    write(watched / "backup.py")

    run = scan(scanner)

    saved = scan_runs.get(run.id)
    assert saved == run
    assert saved.status == ScanStatus.COMPLETED
    assert saved.finished_at is not None
    assert saved.created == 1


def test_failed_scan_is_saved_as_failed(scanner, scan_runs, monkeypatch):
    saved = []
    monkeypatch.setattr(scan_runs, "save", saved.append)
    monkeypatch.setattr(scanner, "_scan_root", lambda *args: 1 / 0)

    with pytest.raises(ZeroDivisionError):
        scan(scanner)

    assert saved[-1].status == ScanStatus.FAILED
    assert saved[-1].error == "division by zero"


def test_runs_cut_off_by_a_crash_become_interrupted(scanner, scan_runs):
    leftover = ScanRun(trigger=ScanTrigger.STARTUP, started_at=datetime.now(UTC))
    scan_runs.save(leftover)

    scanner.interrupt_leftover_runs()

    assert scan_runs.get(leftover.id).status == ScanStatus.INTERRUPTED
