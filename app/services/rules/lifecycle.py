from datetime import UTC, datetime
from pathlib import Path

from app.services.models.artifact import Artifact, ArtifactStatus
from app.services.models.scan import FoundFile
from app.services.rules.classify import CLASSIFIER_VERSION, Classification


def new_artifact(root: Path, found: FoundFile) -> Artifact:
    now = datetime.now(UTC)
    return Artifact(
        root=root,
        relative_path=found.relative_path,
        size=found.size,
        modified_at=found.modified_at,
        hash=found.hash,
        status_changed_at=now,
        first_seen=now,
    )


def apply_found(artifact: Artifact, found: FoundFile) -> bool:
    """Update a known artifact with what the scan found at its path. `True` if anything changed."""
    changed = False

    if artifact.status != ArtifactStatus.ACTIVE:
        set_status(artifact, ArtifactStatus.ACTIVE)
        changed = True

    if (artifact.size, artifact.modified_at) != (found.size, found.modified_at):
        artifact.size = found.size
        artifact.modified_at = found.modified_at
        changed = True

    if artifact.hash != found.hash:
        artifact.hash = found.hash
        changed = True

    if artifact.error is not None:
        artifact.error = None
        changed = True

    return changed


def move(artifact: Artifact, found: FoundFile) -> None:
    artifact.relative_path = found.relative_path
    artifact.size = found.size
    artifact.modified_at = found.modified_at
    artifact.error = None
    if artifact.status != ArtifactStatus.ACTIVE:
        set_status(artifact, ArtifactStatus.ACTIVE)


def set_status(artifact: Artifact, status: ArtifactStatus) -> None:
    artifact.status = status
    artifact.status_changed_at = datetime.now(UTC)


def set_classification(artifact: Artifact, classification: Classification) -> None:
    artifact.kind = classification.kind
    artifact.language = classification.language
    artifact.confidence = classification.confidence
    artifact.reasons = list(classification.reasons)
    artifact.sensitive_reason = classification.sensitive_reason
    artifact.classifier_version = CLASSIFIER_VERSION
