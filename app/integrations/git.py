import os
import shutil
import subprocess
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

# Repo settings, so your global git config can't change copies or stop a commit
LOCAL_CONFIG = {
    "user.name": "Code Kamaji",
    "user.email": "code-kamaji@localhost",
    "commit.gpgsign": "false",  # signing may ask for a passphrase, and nobody is there to type it
    "core.autocrlf": "false",  # copies keep their bytes, line endings included
    "core.hooksPath": ".git/hooks",  # this repo's hooks only: none
}
FIELD = "\x1f"
RECORD = "\x1e"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0  # no console popping up on Windows


class GitError(Exception):
    """Git is missing, or a git command failed."""


class GitConflictError(GitError):
    """A revert clashed with later changes. It was aborted, nothing changed."""


@dataclass(frozen=True, kw_only=True)
class Commit:
    sha: str
    created_at: datetime
    subject: str
    trailers: dict[str, str]  # e.g. {"Code-Kamaji-Run": "<plan ID>"}


def is_git_installed() -> bool:
    return shutil.which("git") is not None


class GitRepo:
    """A git repo through the `git` command line."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def init(self) -> None:
        """Make the folder a repo with `LOCAL_CONFIG`. Does nothing to an existing one but set the config."""
        self._path.mkdir(parents=True, exist_ok=True)
        if not (self._path / ".git").exists():
            self._git("init", "--quiet")
        for key, value in LOCAL_CONFIG.items():
            self._git("config", key, value)

    def head(self) -> str | None:
        """The last commit. `None` if there's no repo or no commit yet."""
        if not (self._path / ".git").exists():
            return None
        try:
            return self._git("rev-parse", "--verify", "--quiet", "HEAD").strip() or None
        except GitError:
            return None

    def commit(self, paths: list[PurePosixPath], message: str) -> str | None:
        """Commit `paths` (written or deleted). `None` if nothing changed."""
        self._git("add", "--all", "--", *(path.as_posix() for path in paths))
        if not self._git("diff", "--cached", "--name-only").strip():
            return None
        self._git("commit", "--quiet", "--file=-", stdin=message)
        return self.head()

    def has_changes(self) -> bool:
        """Are committed files changed or deleted on disk? New files don't count."""
        return bool(self._git("status", "--porcelain", "--untracked-files=no").strip())

    def revert(self, sha: str, message: str) -> str:
        """Undo a commit in a new one. Raises `GitConflictError` if later commits changed the same files."""
        try:
            self._git("revert", "--no-commit", sha)
        except GitError as error:
            with suppress(GitError):  # nothing to abort if the revert never started, e.g. an unknown commit
                self._git("revert", "--abort")
            raise GitConflictError(str(error)) from error
        self._git("commit", "--quiet", "--file=-", stdin=message)
        return self.head() or ""

    def log(self, trailer_keys: list[str]) -> list[Commit]:
        """Every commit, newest first, with the values of `trailer_keys`."""
        if self.head() is None:
            return []
        trailers = [f"%(trailers:key={key},valueonly,separator=%x2C)" for key in trailer_keys]
        output = self._git("log", "--format=" + FIELD.join(["%H", "%cI", "%s", *trailers]) + RECORD)
        commits = []
        for record in output.split(RECORD):
            record = record.strip("\n")  # not strip(): it also drops the field separator, a whitespace character
            if not record:
                continue
            sha, created_at, subject, *values = [field.strip("\n") for field in record.split(FIELD)]
            commits.append(
                Commit(
                    sha=sha,
                    created_at=datetime.fromisoformat(created_at),
                    subject=subject,
                    trailers={key: value for key, value in zip(trailer_keys, values, strict=True) if value},
                )
            )
        return commits

    def _git(self, *args: str, stdin: str | None = None) -> str:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=self._path,
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                creationflags=NO_WINDOW,
                check=False,
            )
        except FileNotFoundError as error:
            raise GitError("git isn't installed: https://git-scm.com/downloads") from error
        if result.returncode != 0:
            raise GitError(f"git {args[0]} failed: {result.stderr.strip() or result.stdout.strip()}")
        return result.stdout
