from dataclasses import fields

from app.services.models.settings import Settings, SettingsChanges

SCOPE_SETTINGS = {"deny_paths", "ignore"}  # changing them can only be caught by a full scan
SCAN_SETTINGS = {"watched_folders", "deny_paths", "ignore", "max_file_size"}  # a running scan uses them


def compare_settings(old: Settings, new: Settings) -> SettingsChanges:
    changed = [item.name for item in fields(Settings) if getattr(old, item.name) != getattr(new, item.name)]
    return SettingsChanges(
        changed=changed,
        added_folders=[folder for folder in new.watched_folders if folder not in old.watched_folders],
        removed_folders=[folder for folder in old.watched_folders if folder not in new.watched_folders],
    )


def affects_scope(changes: SettingsChanges) -> bool:
    """Did files in the watched folders go in or out of scope?"""
    return bool(SCOPE_SETTINGS & set(changes.changed))


def affects_scanning(changes: SettingsChanges) -> bool:
    """Would a running scan be using old settings?"""
    return bool(SCAN_SETTINGS & set(changes.changed))
