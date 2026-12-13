import logging
from datetime import UTC, datetime
from pathlib import PurePosixPath
from threading import Lock
from uuid import UUID, uuid4

from app.integrations.filesystem import read_head
from app.integrations.git import GitRepo
from app.services.models.artifact import Artifact, ArtifactStatus
from app.services.models.library import Plan, TopicSource, Unit
from app.services.models.settings import Settings
from app.services.repositories.artifacts import ArtifactRepository
from app.services.repositories.explanations import ExplanationRepository
from app.services.repositories.library import LibraryRepository
from app.services.rules.classify import decode_text
from app.services.rules.explanations import EXPLAINED_KINDS, find_prompt_version
from app.services.rules.plan import LibraryState, plan_files
from app.services.rules.topics import choose_topic, find_words
from app.services.rules.units import CODE_KINDS, find_projects, is_license, is_project_file, link_files

READ_SIZE = 65536  # bytes of each file read for links and topic hints

logger = logging.getLogger(__name__)


class Planner:
    """Builds library plans: which files go where in the library, and why. Keeps the latest one in memory.

    Quick, no AI calls: it uses the explanations the explainer already saved.
    """

    def __init__(self, artifacts: ArtifactRepository, explanations: ExplanationRepository, settings: Settings) -> None:
        self._artifacts = artifacts
        self._explanations = explanations
        self._settings = settings
        self._plan: Plan | None = None
        self._lock = Lock()

    def use_settings(self, settings: Settings) -> None:
        with self._lock:
            self._settings = settings

    def latest(self) -> Plan | None:
        with self._lock:
            return self._plan

    def build(self) -> Plan:
        with self._lock:
            settings = self._settings
        artifacts = self._artifacts.list_all([ArtifactStatus.ACTIVE])
        projects, loose = find_projects(artifacts)
        described = [artifact for project in projects for artifact in _find_description(project)]
        texts = _read_texts([*(artifact for artifact in loose if artifact.kind in CODE_KINDS), *described])
        units = [*projects, *link_files(loose, texts)]
        ai_topics = self._load_ai_topics(units, settings)

        def choose(unit: Unit) -> tuple[str, TopicSource]:
            members = unit.members
            topics = [ai_topics[artifact.hash] for artifact in members if artifact.hash in ai_topics]
            names = [unit.name, *(unit.path_in_unit(artifact).as_posix() for artifact in members)]
            words = find_words(" ".join([*names, *(texts.get(artifact.id, "") for artifact in members)]))
            return choose_topic(topics, words, settings.topics)

        library_commit = GitRepo(settings.library_path).head()  # read first: a run while planning makes the plan stale
        library = _load_library(LibraryRepository(settings.library_path), artifacts)
        files = plan_files(units, library, choose)
        plan = Plan(
            id=uuid4(),
            created_at=datetime.now(UTC),
            library_path=settings.library_path,
            library_commit=library_commit,
            files=files,
        )
        with self._lock:
            self._plan = plan
        counts = ", ".join(f"{count} {action}" for action, count in plan.counts.items())
        logger.info("Library plan built: %s", counts)
        return plan

    def _load_ai_topics(self, units: list[Unit], settings: Settings) -> dict[str, str]:
        """Each explained file's topic, by hash. Empty if AI is off."""
        if settings.ai is None:
            return {}
        hashes = []
        for unit in units:
            hashes += [artifact.hash for artifact in unit.members if artifact.kind in EXPLAINED_KINDS and artifact.hash]
        answers = self._explanations.list_ready(hashes, settings.ai.model, find_prompt_version(settings.topics))
        return {file_hash: answer.topic for file_hash, answer in answers.items()}


def _find_description(project: Unit) -> list[Artifact]:
    """The files whose words hint at the project's topic: its README and such, else its code. Not its license."""
    files = [
        artifact
        for artifact in project.members
        if is_project_file(artifact.relative_path) and not is_license(artifact.relative_path)
    ]
    return files or [artifact for artifact in project.members if artifact.kind in CODE_KINDS]


def _read_texts(artifacts: list[Artifact]) -> dict[UUID, str]:
    texts = {}
    for artifact in artifacts:
        try:
            text = decode_text(read_head(artifact.root / artifact.relative_path, READ_SIZE))
        except OSError:  # gone or locked since the scan: no links or hints from it
            continue
        if text is not None:
            texts[artifact.id] = text
    return texts


def _load_library(library: LibraryRepository, artifacts: list[Artifact]) -> LibraryState:
    """The manifest, the library's files, and the copies whose source changed, hashed to see if you edited them."""
    manifest = library.load_manifest()
    by_id = {artifact.id: artifact for artifact in artifacts}
    hashes: dict[PurePosixPath, str] = {}
    for path, entry in manifest.items():
        artifact = by_id.get(entry.artifact_id)
        if artifact is not None and artifact.hash != entry.hash:
            current = library.find_hash(path)
            if current is not None:
                hashes[path] = current
    return LibraryState(manifest=manifest, files=library.list_files(), hashes=hashes)
