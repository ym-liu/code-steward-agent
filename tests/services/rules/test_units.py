from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.library import UnitKind
from app.services.rules.units import find_mentions, find_projects, link_files

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
ROOT = Path("/home/ana")


def make_artifact(path, kind=ArtifactKind.SCRIPT, language="Python"):
    return Artifact(
        root=ROOT,
        relative_path=Path(path),
        size=1,
        modified_at=NOW,
        kind=kind,
        language=language,
        status_changed_at=NOW,
        first_seen=NOW,
    )


def paths(artifacts):
    return [artifact.relative_path.as_posix() for artifact in artifacts]


def test_project_is_the_highest_folder_with_a_project_file():
    readme = make_artifact("repo/README.md", ArtifactKind.DOCUMENTATION)
    package = make_artifact("repo/pkg/pyproject.toml", ArtifactKind.CONFIG)
    main = make_artifact("repo/pkg/main.py")
    data = make_artifact("repo/sales.csv", ArtifactKind.DATA)

    projects, loose = find_projects([readme, package, main, data])

    assert [(project.kind, project.name, project.folder) for project in projects] == [
        (UnitKind.PROJECT, "repo", Path("repo"))
    ]
    assert paths(projects[0].members) == [
        "repo/README.md",
        "repo/pkg/main.py",
        "repo/pkg/pyproject.toml",
        "repo/sales.csv",
    ]
    assert loose == []


def test_watched_folder_itself_is_never_a_project():
    readme = make_artifact("README.md", ArtifactKind.DOCUMENTATION)
    script = make_artifact("clean.py")

    projects, loose = find_projects([readme, script])

    assert projects == []
    assert loose == [script]


def test_only_code_files_are_loose():
    files = [make_artifact("sales.csv", ArtifactKind.DATA), make_artifact("notes.txt", ArtifactKind.DOCUMENTATION)]
    script = make_artifact("tool.sh", language="Shell")

    assert find_projects([*files, script])[1] == [script]


def test_wrapper_takes_along_the_script_it_runs_and_its_imports():
    wrapper = make_artifact("run_report.bat", ArtifactKind.WRAPPER, "Batch")
    report = make_artifact("reports/report.py")
    helpers = make_artifact("reports/helpers.py", ArtifactKind.SOURCE)
    texts = {wrapper.id: "python reports\\report.py data\\sales.csv\n", report.id: "from helpers import total\n"}

    units = link_files([wrapper, report, helpers], texts)

    assert len(units) == 1
    assert (units[0].name, units[0].folder, units[0].is_single_file) == ("run_report", Path(), False)
    assert paths(units[0].members) == ["reports/helpers.py", "reports/report.py", "run_report.bat"]
    assert units[0].path_in_unit(report) == PurePosixPath("reports/report.py")


def test_files_linking_nothing_are_units_of_their_own():
    first = make_artifact("tools/clean.py")
    second = make_artifact("tools/backup.py")

    units = link_files([first, second], {first.id: "import os\n", second.id: "print('backup.py done')\n"})

    assert [(unit.name, unit.folder, unit.is_single_file) for unit in units] == [
        ("backup.py", Path("tools"), True),
        ("clean.py", Path("tools"), True),
    ]


def test_python_imports_name_modules_and_packages():
    text = "import utils, pkg.tools as t\nfrom . import helpers\nfrom ..shared.io import (\n    read_csv,\n)\n"

    mentions = find_mentions("Python", text)

    expected = {
        "utils.py",
        "pkg/tools.py",
        "pkg/tools/__init__.py",
        "helpers.py",
        "../shared/io.py",
        "../shared/io/read_csv.py",
    }
    assert expected <= set(mentions)


def test_javascript_relative_imports_are_mentions():
    mentions = find_mentions("JavaScript", "const db = require('./db')\nimport { x } from '../lib/x.js'\n")

    assert {"./db.js", "../lib/x.js"} <= set(mentions)
