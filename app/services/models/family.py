from dataclasses import dataclass
from enum import StrEnum

from app.services.models.artifact import Artifact


class FamilyRelation(StrEnum):
    MAINLINE = "mainline"  # the copy to keep using
    DUPLICATE = "duplicate"  # same content as the mainline
    VARIANT = "variant"  # similar content, e.g. an edited copy


@dataclass(frozen=True, kw_only=True)
class FamilyMember:
    artifact: Artifact
    relation: FamilyRelation


@dataclass(frozen=True, kw_only=True)
class Family:
    """Copies and variants of one file. Found on request, not saved. The mainline comes first."""

    members: list[FamilyMember]

    @property
    def mainline(self) -> Artifact:
        return self.members[0].artifact
