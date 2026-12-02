from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator


def _require_full_path(path: Path) -> Path:
    path = path.expanduser()
    if not path.is_absolute():
        raise ValueError(f"must be a full path, e.g. ~/scripts or C:/scripts, got {path}")
    return path


FullPath = Annotated[Path, AfterValidator(_require_full_path)]
