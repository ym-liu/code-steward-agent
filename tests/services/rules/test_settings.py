from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from app.services.models.settings import BatchLimits, Settings
from app.services.rules.settings import affects_scanning, affects_scope, compare_settings

HOME = Path("/home/ana")
TOOLS = Path("/home/ana/tools")
SETTINGS = Settings(
    watched_folders=[HOME],
    deny_paths=[],
    library_path=HOME / "library",
    ignore=[],
    max_file_size=1000,
    full_scan_interval=timedelta(days=1),
    watcher_batch=BatchLimits(max_paths=100, quiet=timedelta(seconds=1), max_wait=timedelta(seconds=5)),
)


def compare(**changes):
    return compare_settings(SETTINGS, replace(SETTINGS, **changes))


def test_same_settings_change_nothing():
    changes = compare()

    assert changes.changed == []
    assert not affects_scope(changes)
    assert not affects_scanning(changes)


def test_watched_folders_are_split_into_added_and_removed():
    changes = compare(watched_folders=[TOOLS])

    assert changes.changed == ["watched_folders"]
    assert (changes.added_folders, changes.removed_folders) == ([TOOLS], [HOME])


def test_ignore_and_deny_paths_change_the_scope():
    assert affects_scope(compare(ignore=["build/"]))
    assert affects_scope(compare(deny_paths=[TOOLS]))


def test_new_interval_doesnt_change_scanning():
    changes = compare(full_scan_interval=timedelta(days=2))

    assert changes.changed == ["full_scan_interval"]
    assert not affects_scanning(changes)
