from itertools import groupby
from pathlib import PurePosixPath
from uuid import UUID

from app.services.models.library import ManifestEntry

RUN_TRAILER = "Code-Kamaji-Run"  # in a run's commit: the plan ID
UNDO_TRAILER = "Code-Kamaji-Undo"  # in an undo's commit: the run's commit

INDEX_INTRO = "Copies of your code, sorted by topic. Your own files are never changed: each copy says where it's from."


def build_index(manifest: dict[PurePosixPath, ManifestEntry], summaries: dict[str, str]) -> str:
    """INDEX.md: every library file by topic, where it came from, and the AI's summary if there is one."""
    lines = ["# Code Kamaji library", "", INDEX_INTRO]
    paths = sorted(manifest, key=lambda path: path.as_posix())
    for topic, topic_paths in groupby(paths, key=lambda path: path.parts[0]):
        lines += ["", f"## {topic}", ""]
        for path in topic_paths:
            entry = manifest[path]
            line = f"- [{path.relative_to(topic).as_posix()}](<{path.as_posix()}>): from `{entry.source}`"
            summary = summaries.get(entry.hash)
            lines.append(f"{line}. {summary}" if summary else line)
    return "\n".join(lines) + "\n"


def describe_run(copied: int, updated: int, skipped: int, plan_id: UUID) -> str:
    """The commit message, e.g. "Copy 12 files, update 3", with the plan ID as a trailer."""
    parts = []
    if copied:
        parts.append(f"copy {_files(copied)}")
    if updated:
        parts.append(f"update {_files(updated)}")
    lines = [", ".join(parts).capitalize(), ""]
    if skipped:
        lines += [f"Skipped {_files(skipped)} that changed since the plan, see the log.", ""]
    lines.append(f"{RUN_TRAILER}: {plan_id}")
    return "\n".join(lines) + "\n"


def describe_undo(subject: str, commit: str) -> str:
    return f"Undo: {subject}\n\n{UNDO_TRAILER}: {commit}\n"


def _files(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"
