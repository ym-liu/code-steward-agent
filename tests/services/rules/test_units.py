from datetime import UTC, datetime, timedelta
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

    assert find_projects([readme, script]) == ([], [readme, script])


def test_loose_files_no_code_names_are_left_out():
    files = [make_artifact("sales.csv", ArtifactKind.DATA), make_artifact("notes.txt", ArtifactKind.DOCUMENTATION)]
    script = make_artifact("tool.sh", language="Shell")

    units = link_files([*files, script], {script.id: "echo hi\n"})

    assert [unit.members for unit in units] == [[script]]


def test_folder_with_only_a_license_is_a_project():
    for name in ("LICENSE", "LICENSE.txt", "COPYING"):
        projects, _ = find_projects([make_artifact(f"repo/{name}", ArtifactKind.DOCUMENTATION)])
        assert [project.name for project in projects] == ["repo"]

    assert find_projects([make_artifact("repo/license.py")])[0] == []


def test_script_takes_along_the_data_it_reads():
    pipeline = make_artifact("pipeline/run.sh", ArtifactKind.WRAPPER, "Shell")
    scraper = make_artifact("pipeline/scrape.js", language="JavaScript")
    urls = make_artifact("pipeline/urls.txt", ArtifactKind.DOCUMENTATION)
    config = make_artifact("pipeline/configs/base.yaml", ArtifactKind.CONFIG)
    readme = make_artifact("README.md", ArtifactKind.DOCUMENTATION)
    texts = {
        pipeline.id: "# see ../README.md\nnode scrape.js urls.txt > out.jsonl\n",
        scraper.id: 'load("configs/base.yaml")\n',
    }

    units = link_files([pipeline, scraper, urls, config, readme], texts)

    assert [unit.name for unit in units] == ["run"]
    assert paths(units[0].members) == [
        "pipeline/configs/base.yaml",
        "pipeline/run.sh",
        "pipeline/scrape.js",
        "pipeline/urls.txt",
    ]


def test_shared_data_goes_with_the_newest_script_and_keeps_programs_apart():
    old = make_artifact("plot.py")
    new = make_artifact("report.py")
    new.modified_at = NOW + timedelta(days=1)
    sales = make_artifact("sales.csv", ArtifactKind.DATA)

    units = link_files([old, new, sales], {old.id: 'open("sales.csv")', new.id: 'open("sales.csv")'})

    assert [paths(unit.members) for unit in units] == [["plot.py"], ["report.py", "sales.csv"]]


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
