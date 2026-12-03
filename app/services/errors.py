from pathlib import Path

from app.services.models.agent import AgentState


class AgentStateError(Exception):
    """The agent isn't in the state an action needs."""

    def __init__(self, action: str, required: AgentState, actual: AgentState) -> None:
        super().__init__(f"Can only {action} when {required}, it's {actual}")
        self.action = action
        self.required = required
        self.actual = actual


class InvalidConfigError(Exception):
    """config.yaml is missing or invalid. Nothing was reloaded."""


class OutOfScopeError(Exception):
    """Some requested paths are outside the watched folders, protected or ignored."""

    def __init__(self, paths: list[Path]) -> None:
        super().__init__("Paths out of scope")
        self.paths = paths


class InvalidLibraryError(Exception):
    """The library folder can't be used as it is, e.g. its manifest was edited by hand."""


class LibraryConflictError(Exception):
    """A library run or undo can't happen now, e.g. one is in progress or the plan is out of date."""


class UnknownLibraryRunError(Exception):
    """No run with that commit in the library."""


class GitMissingError(Exception):
    """git isn't installed, so the library can't be written."""
