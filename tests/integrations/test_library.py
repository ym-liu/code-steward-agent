import hashlib
import json

from app.integrations.library import (
    MANIFEST_PATH,
    TEMP_SUFFIX,
    copy_if_unchanged,
    list_library_files,
    read_manifest,
    write_text,
)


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


def test_copies_only_unchanged_content(tmp_path):
    source = tmp_path / "report.py"
    source.write_bytes(b"print('hi')\r\n")
    target = tmp_path / "library" / "data-processing" / "report.py"
    right_hash = hashlib.sha256(source.read_bytes()).hexdigest()

    assert copy_if_unchanged(source, target, "some other hash") is False
    assert not target.exists()
    assert copy_if_unchanged(source, target, right_hash) is True
    assert target.read_bytes() == b"print('hi')\r\n"
    assert list(target.parent.iterdir()) == [target]  # no temp file left


def test_half_written_files_are_not_library_files(tmp_path):
    (tmp_path / f".report.py{TEMP_SUFFIX}").write_text("half", encoding="utf-8")

    assert list_library_files(tmp_path) == set()


def test_write_text_replaces_the_file(tmp_path):
    path = tmp_path / "INDEX.md"
    path.write_text("old", encoding="utf-8")

    write_text(path, "new\n")

    assert path.read_bytes() == b"new\n"
