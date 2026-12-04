import json
from dataclasses import replace
from threading import Event

import pytest

from app.integrations.library import INDEX_PATH, MANIFEST_PATH
from app.services.errors import LibraryConflictError, UnknownLibraryRunError
from app.services.library_writer import LibraryWriter
from app.services.models.artifact import ArtifactKind
from app.services.models.library import PlanAction, WriterState
from app.services.planner import Planner
from app.services.repositories.library import LibraryRepository


@pytest.fixture
def planner(artifacts, explanations, library_settings):
    return Planner(artifacts, explanations, library_settings)


@pytest.fixture
def writer(explanations, library_settings):
    writer = LibraryWriter(explanations, library_settings)
    yield writer
    writer.stop()
    writer.join()


def run(planner, writer):
    plan = planner.build()
    writer.start_run(plan)
    writer.join()
    return plan


def actions(plan):
    return {file.source.name: file.action for file in plan.files}


def manifest_paths(library):
    return sorted(json.loads((library / MANIFEST_PATH).read_text(encoding="utf-8"))["files"])


def test_run_copies_files_and_commits_them(planner, writer, save, watched, library):
    save("run_report.bat", "python reports\\report.py\r\n", ArtifactKind.WRAPPER, "Batch")
    save("reports/report.py", "print('report')\n")

    plan = run(planner, writer)

    copy = library / "data-processing" / "run_report" / "run_report.bat"
    assert copy.read_bytes() == (watched / "run_report.bat").read_bytes()
    assert manifest_paths(library) == [
        "data-processing/run_report/reports/report.py",
        "data-processing/run_report/run_report.bat",
    ]
    assert "run_report.bat" in (library / INDEX_PATH).read_text(encoding="utf-8")
    [library_run] = writer.list_runs()
    assert (library_run.message, library_run.plan_id, library_run.undone) == ("Copy 2 files", plan.id, False)
    assert writer.status().state == WriterState.READY


def test_next_plan_keeps_copied_files(planner, writer, save):
    save("report.py", "print('report')\n")
    run(planner, writer)

    assert actions(planner.build()) == {"report.py": PlanAction.KEEP}


def test_plan_made_before_the_last_run_is_refused(planner, writer, save):
    save("report.py", "print('report')\n")
    old_plan = planner.build()
    run(planner, writer)

    with pytest.raises(LibraryConflictError, match="changed since this plan"):
        writer.start_run(old_plan)


def test_file_changed_since_the_plan_is_skipped(planner, writer, save, watched, library):
    save("report.py", "print('report')\n")
    plan = planner.build()
    (watched / "report.py").write_text("print('changed')\n", encoding="utf-8")

    writer.start_run(plan)
    writer.join()

    assert not (library / "data-processing" / "report.py").exists()
    assert writer.list_runs() == []


def test_changed_source_updates_its_copy(planner, writer, save, library):
    report = save("report.py", "print('v1')\n")
    run(planner, writer)
    save("report.py", "print('v2')\n", id=report.id)

    plan = run(planner, writer)

    assert actions(plan) == {"report.py": PlanAction.UPDATE}
    assert (library / "data-processing" / "report.py").read_text(encoding="utf-8") == "print('v2')\n"
    assert [library_run.message for library_run in writer.list_runs()] == ["Update 1 file", "Copy 1 file"]


def test_undo_puts_the_library_back(planner, writer, save, library):
    save("report.py", "print('report')\n")
    run(planner, writer)
    [library_run] = writer.list_runs()

    writer.undo(library_run.commit[:7])

    assert not (library / "data-processing" / "report.py").exists()
    assert LibraryRepository(library).load_manifest() == {}
    assert writer.list_runs()[0].undone
    assert actions(planner.build()) == {"report.py": PlanAction.COPY}


def test_undo_is_refused_twice_or_for_unknown_runs(planner, writer, save):
    save("report.py", "print('report')\n")
    run(planner, writer)
    [library_run] = writer.list_runs()
    writer.undo(library_run.commit)

    with pytest.raises(LibraryConflictError, match="already undone"):
        writer.undo(library_run.commit)
    with pytest.raises(UnknownLibraryRunError):
        writer.undo("0000000")


def test_undo_of_a_run_changed_later_is_refused(planner, writer, save, library):
    report = save("report.py", "print('v1')\n")
    run(planner, writer)
    first = writer.list_runs()[0]
    save("report.py", "print('v2')\n", id=report.id)
    run(planner, writer)

    with pytest.raises(LibraryConflictError, match="later run"):
        writer.undo(first.commit)

    assert (library / "data-processing" / "report.py").read_text(encoding="utf-8") == "print('v2')\n"


def test_one_run_at_a_time(planner, writer, save, monkeypatch):
    save("report.py", "print('report')\n")
    gate = Event()
    copy = LibraryRepository.copy

    def slow_copy(self, *args):
        gate.wait(5)
        return copy(self, *args)

    monkeypatch.setattr(LibraryRepository, "copy", slow_copy)
    plan = planner.build()
    writer.start_run(plan)

    status = writer.status()
    assert (status.state, status.plan_id, status.total) == (WriterState.COPYING, plan.id, 1)
    with pytest.raises(LibraryConflictError, match="in progress"):
        writer.start_run(plan)
    gate.set()
    writer.join()


def test_plan_for_another_library_path_is_refused(planner, writer, save, library_settings, tmp_path):
    save("report.py", "print('report')\n")
    plan = planner.build()
    writer.use_settings(replace(library_settings, library_path=tmp_path / "other-library"))

    with pytest.raises(LibraryConflictError, match="changed since this plan"):
        writer.start_run(plan)


def test_undo_over_edits_in_the_library_is_refused(planner, writer, save, library):
    save("report.py", "print('report')\n")
    run(planner, writer)
    [library_run] = writer.list_runs()
    copy = library / "data-processing" / "report.py"
    copy.write_text("print('my edit')\n", encoding="utf-8")

    with pytest.raises(LibraryConflictError, match="commit or undo your edits"):
        writer.undo(library_run.commit)

    assert copy.read_text(encoding="utf-8") == "print('my edit')\n"
