import hashlib
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from app.services.models.artifact import Artifact
from app.services.models.family import Family, FamilyMember, FamilyRelation
from app.services.rules.classify import decode_text
from app.services.rules.groups import find_groups

FINGERPRINT_BITS = 63  # not 64, so it fits a signed SQLite INTEGER
MAX_VARIANT_DISTANCE = 10  # bits that differ. Edited copies differ by about 1 to 9, unrelated files by 18+


def fingerprint(head: bytes) -> int | None:
    """A simhash of the file's lines: similar files get fingerprints with few different bits.

    `None` for binary files and files with no text.
    """
    text = decode_text(head)
    if text is None:
        return None
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if not lines:
        return None

    # Each line votes on every bit: +1 if its hash has the bit, -1 if not
    votes = [0] * FINGERPRINT_BITS
    for line in lines:
        line_hash = int.from_bytes(hashlib.blake2b(line.encode(), digest_size=8).digest())
        for bit in range(FINGERPRINT_BITS):
            votes[bit] += 1 if line_hash >> bit & 1 else -1
    return sum(1 << bit for bit in range(FINGERPRINT_BITS) if votes[bit] > 0)


def is_duplicate(a: Artifact, b: Artifact) -> bool:
    """Same content."""
    return a.hash is not None and a.hash == b.hash


def is_variant(a: Artifact, b: Artifact) -> bool:
    """Same name and kind, similar but not the same content, e.g. an edited copy."""
    if a.fingerprint is None or b.fingerprint is None or is_duplicate(a, b):
        return False
    same_name = a.relative_path.name.lower() == b.relative_path.name.lower()
    distance = (a.fingerprint ^ b.fingerprint).bit_count()
    return same_name and a.kind == b.kind and distance <= MAX_VARIANT_DISTANCE


def find_mainline(members: list[Artifact]) -> Artifact:
    """The newest copy, since it's likely the one in use. Then the first seen, then by path."""
    return min(
        members, key=lambda artifact: (-artifact.modified_at.timestamp(), artifact.first_seen, *_location(artifact))
    )


def build_family(members: list[Artifact]) -> Family:
    mainline = find_mainline(members)
    others = [artifact for artifact in members if artifact.id != mainline.id]
    duplicates = [artifact for artifact in others if is_duplicate(artifact, mainline)]
    variants = [artifact for artifact in others if not is_duplicate(artifact, mainline)]

    family_members = [FamilyMember(artifact=mainline, relation=FamilyRelation.MAINLINE)]
    for artifact in sorted(duplicates, key=_location):
        family_members.append(FamilyMember(artifact=artifact, relation=FamilyRelation.DUPLICATE))
    for artifact in sorted(variants, key=_location):
        family_members.append(FamilyMember(artifact=artifact, relation=FamilyRelation.VARIANT))
    return Family(members=family_members)


def group_families(artifacts: list[Artifact]) -> list[Family]:
    """Splits artifacts into families: copies and variants, and theirs. A file with neither is a family of one."""
    by_id = {artifact.id: artifact for artifact in artifacts}
    by_hash = defaultdict(list)
    by_name = defaultdict(list)
    for artifact in artifacts:
        if artifact.hash is not None:
            by_hash[artifact.hash].append(artifact.id)
        by_name[artifact.relative_path.name.lower(), artifact.kind].append(artifact)

    links = []
    for ids in by_hash.values():
        links += [(ids[0], other) for other in ids[1:]]
    for named in by_name.values():
        links += [(a.id, b.id) for a, b in combinations(named, 2) if is_variant(a, b)]

    groups = find_groups(by_id, links)
    return [build_family([by_id[artifact_id] for artifact_id in group]) for group in groups]


def _location(artifact: Artifact) -> tuple[Path, Path]:
    return artifact.root, artifact.relative_path
