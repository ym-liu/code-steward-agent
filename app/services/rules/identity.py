from app.services.models.artifact import Artifact
from app.services.models.scan import FoundFile


def is_modified(artifact: Artifact, found: FoundFile) -> bool:
    """Did the content change? A touch with the same content doesn't count."""
    if (artifact.size, artifact.modified_at) == (found.size, found.modified_at):
        return False
    return found.hash is None or found.hash != artifact.hash


def match_moves(vanished: list[Artifact], appeared: list[FoundFile]) -> list[tuple[Artifact, FoundFile]]:
    """Pair each new file with a vanished artifact that had the same hash."""
    vanished_by_hash: dict[str, list[Artifact]] = {}
    for artifact in vanished:
        if artifact.hash:
            vanished_by_hash.setdefault(artifact.hash, []).append(artifact)

    moves = []
    for found in appeared:
        candidates = vanished_by_hash.get(found.hash or "")
        if candidates:
            moves.append((candidates.pop(), found))
    return moves
