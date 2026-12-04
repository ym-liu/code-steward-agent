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
        file_id=found.file_id,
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

    if (artifact.hash, artifact.file_id) != (found.hash, found.file_id):
        artifact.hash = found.hash
        artifact.file_id = found.file_id  # saving by replacing the file gives it a new ID
        changed = True

    if artifact.error is not None:
        artifact.error = None
        changed = True

    return changed


def move(artifact: Artifact, found: FoundFile) -> None:
    artifact.relative_path = found.relative_path
    artifact.size = found.size
    artifact.modified_at = found.modified_at
    artifact.hash = found.hash  # a file ID match can be renamed and edited
    artifact.file_id = found.file_id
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
