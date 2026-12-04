from app.services.models.artifact import Artifact
from app.services.models.scan import FoundFile


def is_modified(artifact: Artifact, found: FoundFile) -> bool:
    """Did the content change? A touch with the same content doesn't count."""
    if (artifact.size, artifact.modified_at) == (found.size, found.modified_at):
        return False
    return found.hash is None or found.hash != artifact.hash


def match_moves(vanished: list[Artifact], appeared: list[FoundFile]) -> list[tuple[Artifact, FoundFile]]:
    """Pair new files with vanished artifacts: first by file ID, then by hash.

    A file ID also finds files renamed and edited, or too big to hash.
    A hash finds moves done as a copy and a delete, e.g. between drives.
    """
    vanished_by_id = {artifact.file_id: artifact for artifact in vanished if artifact.file_id}
    moves = []
    not_matched = []
    for found in appeared:
        artifact = vanished_by_id.pop(found.file_id, None) if found.file_id else None
        if artifact is None:
            not_matched.append(found)
        else:
            moves.append((artifact, found))

    moved_ids = {artifact.id for artifact, _ in moves}
    vanished_by_hash: dict[str, list[Artifact]] = {}
    for artifact in vanished:
        if artifact.hash and artifact.id not in moved_ids:
            vanished_by_hash.setdefault(artifact.hash, []).append(artifact)

    for found in not_matched:
        candidates = vanished_by_hash.get(found.hash or "")
        if candidates:
            moves.append((candidates.pop(), found))
    return moves
