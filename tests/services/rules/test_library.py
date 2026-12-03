from pathlib import Path, PurePosixPath
from uuid import UUID

from app.services.models.library import ManifestEntry
from app.services.rules.library import build_index, describe_run, describe_undo

PLAN_ID = UUID("6f1c2a9e-0b7d-4c1e-9a3f-2d5e8b7c4a10")


def entry(source, file_hash):
    return ManifestEntry(artifact_id=PLAN_ID, source=Path(source), hash=file_hash)


def test_index_lists_files_by_topic_with_summaries():
    manifest = {
        PurePosixPath("data-processing/run_report/run_report.bat"): entry("/home/ana/run_report.bat", "a"),
        PurePosixPath("data-processing/report.py"): entry("/home/ana/report.py", "b"),
        PurePosixPath("other/notes.py"): entry("/home/ana/my notes.py", "c"),
    }

    index = build_index(manifest, {"b": "Sums sales by region."})

    assert index.splitlines()[4:] == [
        "## data-processing",
        "",
        f"- [report.py](<data-processing/report.py>): from `{Path('/home/ana/report.py')}`. Sums sales by region.",
        "- [run_report/run_report.bat](<data-processing/run_report/run_report.bat>): "
        f"from `{Path('/home/ana/run_report.bat')}`",
        "",
        "## other",
        "",
        f"- [notes.py](<other/notes.py>): from `{Path('/home/ana/my notes.py')}`",
    ]


def test_run_message_counts_files_and_names_the_plan():
    assert describe_run(12, 3, 0, PLAN_ID) == f"Copy 12 files, update 3 files\n\nCode-Kamaji-Run: {PLAN_ID}\n"
    assert describe_run(0, 1, 2, PLAN_ID) == (
        f"Update 1 file\n\nSkipped 2 files that changed since the plan, see the log.\n\nCode-Kamaji-Run: {PLAN_ID}\n"
    )


def test_undo_message_names_the_run():
    assert describe_undo("Copy 1 file", "abc123") == "Undo: Copy 1 file\n\nCode-Kamaji-Undo: abc123\n"
