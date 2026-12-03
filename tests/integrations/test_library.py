import json

from app.integrations.library import MANIFEST_PATH, list_library_files, read_manifest


def test_missing_library_has_no_manifest_or_files(tmp_path):
    library = tmp_path / "library"

    assert read_manifest(library) == {}
    assert list_library_files(library) == set()


def test_reads_the_manifest(tmp_path):
    (tmp_path / MANIFEST_PATH).parent.mkdir()
    (tmp_path / MANIFEST_PATH).write_text(json.dumps({"files": {}}), encoding="utf-8")

    assert read_manifest(tmp_path) == {"files": {}}


def test_lists_library_files_but_not_git_or_our_own(tmp_path):
    for path in ["data-processing/report.py", ".git/HEAD", ".kamaji/manifest.json", "notes.md"]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("x", encoding="utf-8")

    assert {path.as_posix() for path in list_library_files(tmp_path)} == {"data-processing/report.py", "notes.md"}
