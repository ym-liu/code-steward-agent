import hashlib
from pathlib import Path

from app.services.models.artifact import Artifact
from app.services.models.family import Family, FamilyMember, FamilyRelation
from app.services.rules.classify import decode_text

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


def build_family(members: list[Artifact]) -> Family:
    """Picks the mainline: the newest copy, since it's likely the one in use. Then the first seen, then by path."""
    mainline = min(
        members, key=lambda artifact: (-artifact.modified_at.timestamp(), artifact.first_seen, *_location(artifact))
    )
    others = [artifact for artifact in members if artifact.id != mainline.id]
    duplicates = [artifact for artifact in others if is_duplicate(artifact, mainline)]
    variants = [artifact for artifact in others if not is_duplicate(artifact, mainline)]

    family_members = [FamilyMember(artifact=mainline, relation=FamilyRelation.MAINLINE)]
    for artifact in sorted(duplicates, key=_location):
        family_members.append(FamilyMember(artifact=artifact, relation=FamilyRelation.DUPLICATE))
    for artifact in sorted(variants, key=_location):
        family_members.append(FamilyMember(artifact=artifact, relation=FamilyRelation.VARIANT))
    return Family(members=family_members)


def _location(artifact: Artifact) -> tuple[Path, Path]:
    return artifact.root, artifact.relative_path
