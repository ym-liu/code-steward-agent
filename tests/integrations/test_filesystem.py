import hashlib
from datetime import UTC

import pytest

from app.integrations.filesystem import hash_file, is_gone, stat_file, total_size, walk_files


def write(path, text="print('hi')"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def keep_all(path, is_folder):
    return True


def walk(root, keep=keep_all):
    unreadable = []
    files = {path.relative_to(root).as_posix() for path in walk_files(root, keep, unreadable.append)}
    return files, unreadable


# walk_files


def test_walk_yields_files_at_any_depth(tmp_path):
    write(tmp_path / "backup.py")
    write(tmp_path / "tools" / "deep" / "deploy.sh")

    files, _ = walk(tmp_path)

    assert files == {"backup.py", "tools/deep/deploy.sh"}


def test_walk_never_enters_rejected_folders(tmp_path):
    write(tmp_path / "node_modules" / "lib.js")
    asked = []

    def keep(path, is_folder):
        asked.append(path.name)
        return path.name != "node_modules"

    files, _ = walk(tmp_path, keep)

    assert files == set()
    assert "lib.js" not in asked


def test_walk_skips_rejected_files(tmp_path):
    write(tmp_path / "backup.py")
    write(tmp_path / "notes.tmp")

    files, _ = walk(tmp_path, lambda path, is_folder: path.suffix != ".tmp")

    assert files == {"backup.py"}


def test_walk_skips_symlinks(tmp_path):
    target = write(tmp_path / "outside" / "real.py")
    root = tmp_path / "watched"
    root.mkdir()
    try:
        (root / "link.py").symlink_to(target)
    except OSError:
        pytest.skip("creating symlinks needs extra rights on this OS")

    files, _ = walk(root)

    assert files == set()


def test_walk_reports_unreadable_folders(tmp_path):
    missing = tmp_path / "unplugged"

    files, unreadable = walk(missing)

    assert files == set()
    assert unreadable == [missing]


def test_walk_of_a_file_yields_just_that_file(tmp_path):
    path = write(tmp_path / "backup.py")

    assert list(walk_files(path, keep_all, [].append)) == [path]


# is_gone


def test_missing_path_is_gone(tmp_path):
    assert is_gone(tmp_path / "deleted.py")


def test_existing_path_is_not_gone(tmp_path):
    assert not is_gone(write(tmp_path / "backup.py"))


def test_unreadable_path_is_not_gone(tmp_path, monkeypatch):
    def deny(self):
        raise PermissionError("denied")

    monkeypatch.setattr("pathlib.Path.lstat", deny)

    assert not is_gone(tmp_path / "private.py")


# stat_file and hash_file


def test_stat_gives_size_and_utc_time(tmp_path):
    path = write(tmp_path / "backup.py", "12345")

    stat = stat_file(path)

    assert stat.size == 5
    assert stat.modified_at.tzinfo == UTC


def test_hash_is_sha256_of_the_content(tmp_path):
    path = write(tmp_path / "backup.py", "print('backup')")

    assert hash_file(path) == hashlib.sha256(b"print('backup')").hexdigest()


def test_total_size_counts_files_named_like_it(tmp_path):
    (tmp_path / "kamaji.sqlite3").write_bytes(b"x" * 10)
    (tmp_path / "kamaji.sqlite3-wal").write_bytes(b"x" * 5)
    (tmp_path / "other.sqlite3").write_bytes(b"x" * 100)

    assert total_size(tmp_path / "kamaji.sqlite3") == 15
    assert total_size(tmp_path / "missing" / "kamaji.log") == 0
