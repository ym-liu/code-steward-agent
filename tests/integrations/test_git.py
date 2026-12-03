from pathlib import PurePosixPath

import pytest

from app.integrations.git import GitConflictError, GitRepo


@pytest.fixture
def repo(tmp_path):
    repo = GitRepo(tmp_path / "library")
    repo.init()
    return repo


def write(repo_path, name, text):
    (repo_path / name).write_text(text, encoding="utf-8")
    return PurePosixPath(name)


def test_new_repo_has_no_head(tmp_path, repo):
    assert repo.head() is None
    assert GitRepo(tmp_path / "missing").head() is None


def test_commits_only_when_something_changed(tmp_path, repo):
    path = write(tmp_path / "library", "a.py", "print('a')\n")

    commit = repo.commit([path], "Copy 1 file\n")

    assert commit is not None
    assert repo.head() == commit
    assert repo.commit([path], "Nothing\n") is None


def test_keeps_line_endings_whatever_the_global_config(tmp_path, repo):
    library = tmp_path / "library"
    (library / "a.bat").write_bytes(b"echo hi\r\n")
    repo.commit([PurePosixPath("a.bat")], "Copy\n")
    (library / "a.bat").write_bytes(b"echo bye\r\n")
    update = repo.commit([PurePosixPath("a.bat")], "Update\n")

    repo.revert(update or "", "Undo\n")  # revert writes the file back from git

    assert (library / "a.bat").read_bytes() == b"echo hi\r\n"


def test_log_reads_trailers(tmp_path, repo):
    path = write(tmp_path / "library", "a.py", "print('a')\n")
    commit = repo.commit([path], "Copy 1 file\n\nCode-Kamaji-Run: 123\n")

    [logged] = repo.log(["Code-Kamaji-Run", "Code-Kamaji-Undo"])

    assert (logged.sha, logged.subject, logged.trailers) == (commit, "Copy 1 file", {"Code-Kamaji-Run": "123"})


def test_revert_undoes_a_commit(tmp_path, repo):
    library = tmp_path / "library"
    write(library, "a.py", "one\n")
    repo.commit([PurePosixPath("a.py")], "First\n")
    write(library, "a.py", "two\n")
    second = repo.commit([PurePosixPath("a.py")], "Second\n")

    repo.revert(second or "", "Undo second\n")

    assert (library / "a.py").read_text(encoding="utf-8") == "one\n"
    assert repo.log([])[0].subject == "Undo second"


def test_revert_conflict_is_aborted(tmp_path, repo):
    library = tmp_path / "library"
    write(library, "a.py", "one\n")
    first = repo.commit([PurePosixPath("a.py")], "First\n")
    write(library, "a.py", "two\n")
    repo.commit([PurePosixPath("a.py")], "Second\n")
    head = repo.head()

    with pytest.raises(GitConflictError):
        repo.revert(first or "", "Undo first\n")

    assert repo.head() == head
    assert (library / "a.py").read_text(encoding="utf-8") == "two\n"
