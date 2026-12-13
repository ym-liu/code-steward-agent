import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.library import ManifestEntry, PlanAction, TopicSource, Unit, UnitKind
from app.services.rules.families import fingerprint
from app.services.rules.plan import LibraryState, plan_files

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
ROOT = Path("/home/ana")
SCRIPT = "\n".join(f"step_{number} = run('task {number}')" for number in range(20))
EMPTY = LibraryState(manifest={}, files=set(), hashes={})


def make_artifact(path, content=SCRIPT, **changes):
    data = content.encode()
    return Artifact(
        root=ROOT,
        relative_path=Path(path),
        size=len(data),
        modified_at=changes.pop("modified_at", NOW),
        hash=changes.pop("hash", hashlib.sha256(data).hexdigest()),
        fingerprint=fingerprint(data),
        kind=changes.pop("kind", ArtifactKind.SCRIPT),
        status_changed_at=NOW,
        first_seen=NOW,
        **changes,
    )


def files_unit(*members, name=None, folder="."):
    name = name or members[0].relative_path.name
    return Unit(kind=UnitKind.FILES, name=name, root=ROOT, folder=Path(folder), members=list(members))


def project(folder, *members):
    return Unit(kind=UnitKind.PROJECT, name=Path(folder).name, root=ROOT, folder=Path(folder), members=list(members))


def plan(units, library=EMPTY):
    """Planned files by their path in the watched folder."""
    planned = plan_files(units, library, lambda _unit: ("data-processing", TopicSource.HINTS))
    return {file.source.relative_to(ROOT).as_posix(): file for file in planned}


def targets(planned):
    return {path: file.target and file.target.as_posix() for path, file in planned.items()}


def manifest_entry(artifact, file_hash=None):
    return ManifestEntry(artifact_id=artifact.id, source=ROOT / artifact.relative_path, hash=file_hash or artifact.hash)


def test_single_file_goes_in_its_topic_folder():
    report = make_artifact("downloads/report.py")

    planned = plan([files_unit(report, folder="downloads")])["downloads/report.py"]

    assert (planned.action, planned.target, planned.unit) == (
        PlanAction.COPY,
        PurePosixPath("data-processing/report.py"),
        PurePosixPath("data-processing/report.py"),
    )
    assert (planned.topic, planned.topic_source) == ("data-processing", TopicSource.HINTS)


def test_linked_files_share_a_folder_and_keep_their_layout():
    wrapper = make_artifact("run_report.bat", "python reports\\report.py")
    report = make_artifact("reports/report.py")

    planned = plan([files_unit(wrapper, report, name="run_report")])

    assert targets(planned) == {
        "run_report.bat": "data-processing/run_report/run_report.bat",
        "reports/report.py": "data-processing/run_report/reports/report.py",
    }
    assert planned["run_report.bat"].unit == PurePosixPath("data-processing/run_report")


def test_taken_names_get_a_number():
    report = make_artifact("report.py")
    first = make_artifact("a/tool/main.py", "print('a')")
    second = make_artifact("b/tool/main.py", "print('b')")
    library = LibraryState(manifest={}, files={PurePosixPath("data-processing/report.py")}, hashes={})

    planned = plan([files_unit(report), project("a/tool", first), project("b/tool", second)], library)

    assert targets(planned) == {
        "report.py": "data-processing/report-2.py",
        "a/tool/main.py": "data-processing/tool/main.py",
        "b/tool/main.py": "data-processing/tool-2/main.py",
    }


def test_sensitive_and_unhashed_files_are_skipped():
    key = make_artifact("app/deploy_key.py", sensitive_reason="private key")
    big = make_artifact("app/model.py", hash=None)
    unreadable = make_artifact("app/locked.py", hash=None, error="permission denied")

    planned = plan([project("app", key, big, unreadable)])

    assert {path: (file.action, file.reason, file.target) for path, file in planned.items()} == {
        "app/deploy_key.py": (PlanAction.SKIP, "sensitive: private key", None),
        "app/model.py": (PlanAction.SKIP, "over the size limit", None),
        "app/locked.py": (PlanAction.SKIP, "permission denied", None),
    }


def test_project_with_files_all_in_another_project_is_skipped():
    newer = make_artifact("tool/main.py", modified_at=NOW + timedelta(days=1))
    older = make_artifact("tool-backup/main.py")
    bigger = make_artifact("tool-v2/main.py")
    extra = make_artifact("tool-v2/extra.py", "print('more')")

    planned = plan([project("tool", newer), project("tool-backup", older), project("tool-v2", bigger, extra)])

    assert planned["tool-v2/main.py"].action == PlanAction.COPY
    assert planned["tool/main.py"].reason == f"copy of project {ROOT / 'tool-v2'}"
    assert planned["tool-backup/main.py"].reason == f"copy of project {ROOT / 'tool-v2'}"


def test_loose_copy_of_a_project_file_is_skipped():
    in_project = make_artifact("app/clean.py")
    loose = make_artifact("downloads/clean_copy.py")

    planned = plan([project("app", in_project), files_unit(loose, folder="downloads")])

    assert planned["downloads/clean_copy.py"].reason == f"copy of {ROOT / 'app/clean.py'}"


def test_only_the_newest_loose_version_is_copied():
    newest = make_artifact("new/report.py", SCRIPT + "\nextra = 1", modified_at=NOW + timedelta(days=1))
    older = make_artifact("old/report.py")
    copy = make_artifact("copies/report_copy.py", SCRIPT + "\nextra = 1")

    planned = plan([files_unit(newest), files_unit(older), files_unit(copy)])

    assert planned["new/report.py"].action == PlanAction.COPY
    assert planned["old/report.py"].reason == f"older version of {ROOT / 'new/report.py'}"
    assert planned["copies/report_copy.py"].reason == f"copy of {ROOT / 'new/report.py'}"


def test_copied_files_keep_their_place_even_if_the_topic_changes():
    report = make_artifact("report.py")
    library = LibraryState(
        manifest={PurePosixPath("exercises/report.py"): manifest_entry(report)},
        files={PurePosixPath("exercises/report.py")},
        hashes={},
    )

    planned = plan([files_unit(report)], library)["report.py"]

    assert (planned.action, planned.target) == (PlanAction.KEEP, PurePosixPath("exercises/report.py"))


def test_new_file_in_a_copied_project_joins_its_folder():
    train = make_artifact("trainer/train.py")
    utils = make_artifact("trainer/utils.py", "print('utils')")
    library = LibraryState(
        manifest={PurePosixPath("machine-learning/trainer/train.py"): manifest_entry(train)},
        files={PurePosixPath("machine-learning/trainer/train.py")},
        hashes={},
    )

    planned = plan([project("trainer", train, utils)], library)

    assert targets(planned) == {
        "trainer/train.py": "machine-learning/trainer/train.py",
        "trainer/utils.py": "machine-learning/trainer/utils.py",
    }
    assert planned["trainer/utils.py"].action == PlanAction.COPY


def test_changed_source_is_updated_unless_you_changed_the_library_copy():
    report = make_artifact("report.py")
    path = PurePosixPath("data-processing/report.py")
    manifest = {path: manifest_entry(report, file_hash="old")}

    def action(hashes):
        planned = plan([files_unit(report)], LibraryState(manifest=manifest, files={path}, hashes=hashes))
        return planned["report.py"].action, planned["report.py"].reason

    assert action({path: "old"}) == (PlanAction.UPDATE, None)
    assert action({path: "edited"}) == (PlanAction.SKIP, "you edited the library copy")
    assert action({}) == (PlanAction.SKIP, "you deleted the library copy")


def test_older_loose_version_of_a_file_copied_with_its_wrapper_is_skipped():
    wrapper = make_artifact("run_report.bat", "python reports\report.py")
    report = make_artifact("reports/report.py", SCRIPT + "\nextra = 1", modified_at=NOW + timedelta(days=1))
    older = make_artifact("archive/report.py")

    planned = plan([files_unit(wrapper, report, name="run_report"), files_unit(older, folder="archive")])

    assert planned["archive/report.py"].reason == f"older version of {ROOT / 'reports/report.py'}"


def test_older_version_is_skipped_with_the_data_only_it_reads():
    old = make_artifact("archive/report.py", SCRIPT.replace("task 3", "old 3"))
    data = make_artifact("archive/sales.csv", "region\n", kind=ArtifactKind.DATA)
    new = make_artifact("report.py", modified_at=NOW + timedelta(days=1))

    planned = plan([files_unit(old, data, folder="archive"), files_unit(new)])

    assert planned["report.py"].action == PlanAction.COPY
    assert planned["archive/report.py"].reason == f"older version of {ROOT / 'report.py'}"
    assert planned["archive/sales.csv"].reason == "the code that reads it isn't copied"


def test_big_data_files_stay_out_of_the_library():
    script = make_artifact("report.py")
    data = make_artifact("sales.csv", "region\n", kind=ArtifactKind.DATA)
    data.size = 11 * 1024 * 1024

    planned = plan([files_unit(script, data, name="report")])

    assert planned["sales.csv"].reason == "data file over 10 MB"
    assert planned["report.py"].action == PlanAction.COPY


def test_data_copied_with_another_script_doesnt_move_a_new_one():
    script = make_artifact("report.py")
    data = make_artifact("data/sales.csv", "region\n", kind=ArtifactKind.DATA)
    copied = PurePosixPath("data-processing/plot/data/sales.csv")
    library = LibraryState(manifest={copied: manifest_entry(data)}, files={copied}, hashes={})

    planned = plan([files_unit(script, data, name="report")], library)

    assert targets(planned) == {
        "report.py": "data-processing/report/report.py",
        "data/sales.csv": "data-processing/plot/data/sales.csv",
    }
