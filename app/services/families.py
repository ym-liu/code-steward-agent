from uuid import UUID

from app.services.models.artifact import Artifact, ArtifactStatus
from app.services.models.family import Family
from app.services.repositories.artifacts import ArtifactRepository
from app.services.rules.families import build_family, is_duplicate, is_variant

MAX_FAMILY_SIZE = 1000  # stops a very common file, e.g. an empty __init__.py, from loading the whole DB


class FamilyFinder:
    """Finds an artifact's family: its copies, its variants, and theirs. Only active artifacts join."""

    def __init__(self, artifacts: ArtifactRepository) -> None:
        self._artifacts = artifacts

    def find(self, artifact: Artifact) -> Family:
        if artifact.status != ArtifactStatus.ACTIVE:
            return build_family([artifact])

        members = {artifact.id: artifact}
        candidates: dict[UUID, Artifact] = {}  # same name or hash as a member, not linked to one yet
        loaded_names: set[str] = set()
        loaded_hashes: set[str] = set()
        new_members = [artifact]
        while new_members and len(members) < MAX_FAMILY_SIZE:
            # Check: Load each new member's name and hash once
            for member in new_members:
                for candidate in self._load_candidates(member, loaded_names, loaded_hashes):
                    if candidate.id not in members:
                        candidates[candidate.id] = candidate

            # Check: Candidates linked to any member join
            new_members = []
            for candidate in candidates.values():
                if any(_is_related(candidate, member) for member in members.values()):
                    new_members.append(candidate)
            for member in new_members[: MAX_FAMILY_SIZE - len(members)]:
                members[member.id] = member
                del candidates[member.id]
        return build_family(list(members.values()))

    def _load_candidates(self, artifact: Artifact, loaded_names: set[str], loaded_hashes: set[str]) -> list[Artifact]:
        candidates = []
        name = artifact.relative_path.name.lower()
        if name not in loaded_names:
            loaded_names.add(name)
            candidates += self._artifacts.list_named(name, [ArtifactStatus.ACTIVE])
        if artifact.hash is not None and artifact.hash not in loaded_hashes:
            loaded_hashes.add(artifact.hash)
            candidates += self._artifacts.list_with_hash(artifact.hash, [ArtifactStatus.ACTIVE])
        return candidates


def _is_related(a: Artifact, b: Artifact) -> bool:
    return is_duplicate(a, b) or is_variant(a, b)
