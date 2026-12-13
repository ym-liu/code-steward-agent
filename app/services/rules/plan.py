from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.services.models.artifact import Artifact
from app.services.models.family import FamilyRelation
from app.services.models.library import ManifestEntry, PlanAction, PlannedFile, TopicSource, Unit, UnitKind
from app.services.rules.families import group_families
from app.services.rules.units import CODE_KINDS

MAX_DATA_SIZE = 10 * 1024 * 1024  # bigger files a script reads stay out: git keeps every version forever

type TopicChooser = Callable[[Unit], tuple[str, TopicSource]]


@dataclass(frozen=True, kw_only=True)
class LibraryState:
    """The library as a plan sees it."""

    manifest: dict[PurePosixPath, ManifestEntry]
    files: set[PurePosixPath]  # every file in the library folder, ours or not
    hashes: dict[PurePosixPath, str]  # content now, of copies whose source changed. Missing: the copy was deleted


def plan_files(units: list[Unit], library: LibraryState, choose_topic: TopicChooser) -> list[PlannedFile]:
    """Where each file of each unit goes, and what to do there. Units keep their library folder once copied."""
    skips = _find_skips(units)
    places = _Places(library)
    planned = []
    for unit in units:
        kept = [artifact for artifact in unit.members if artifact.id not in skips]
        if kept:
            planned += places.place(unit, kept, *choose_topic(unit))

    skipped = [artifact for unit in units for artifact in unit.members if artifact.id in skips]
    for artifact in sorted(skipped, key=_full_path):
        planned.append(
            PlannedFile(
                artifact_id=artifact.id,
                source=_full_path(artifact),
                hash=artifact.hash,
                action=PlanAction.SKIP,
                reason=skips[artifact.id],
            )
        )
    return planned


def _find_skips(units: list[Unit]) -> dict[UUID, str]:
    """Files that aren't copied, and why: sensitive, unreadable, or a copy of a file that is."""
    skips = {}
    for unit in units:
        for artifact in unit.members:
            reason = _find_file_skip(artifact)
            if reason is None and unit.kind == UnitKind.FILES and not _is_code(artifact):
                reason = "data file over 10 MB" if artifact.size > MAX_DATA_SIZE else None
            if reason is not None:
                skips[artifact.id] = reason

    # Check: Whole projects that are copies of another
    projects = [unit for unit in units if unit.kind == UnitKind.PROJECT]
    for project, original in _find_project_copies(projects, skips):
        for artifact in project.members:
            skips.setdefault(artifact.id, f"copy of project {original.root / original.folder}")

    skips |= _find_single_copies(units, skips)

    # Check: Data files whose code isn't copied
    for unit in units:
        if unit.kind == UnitKind.FILES and all(artifact.id in skips for artifact in unit.members if _is_code(artifact)):
            for artifact in unit.members:
                skips.setdefault(artifact.id, "the code that reads it isn't copied")
    return skips


def _find_file_skip(artifact: Artifact) -> str | None:
    if artifact.sensitive_reason is not None:
        return f"sensitive: {artifact.sensitive_reason}"
    if artifact.hash is None:
        return artifact.error or "over the size limit"
    return None


def _find_single_copies(units: list[Unit], skips: dict[UUID, str]) -> dict[UUID, str]:
    """Single loose code files copied with a bigger unit, or with a newer version anywhere."""
    singles = {}
    for unit in units:
        code = [artifact for artifact in unit.members if _is_code(artifact)]
        if unit.kind == UnitKind.FILES and len(code) == 1 and code[0].id not in skips:
            singles[code[0].id] = code[0]
    names = {artifact.relative_path.name.lower() for artifact in singles.values()}
    hashes = {artifact.hash for artifact in singles.values()}

    # Check: Only bigger-unit files that may be related to a single, so families stay quick to group
    copied = []
    for unit in units:
        for artifact in unit.members:
            if artifact.id in singles or artifact.id in skips:
                continue
            if artifact.relative_path.name.lower() in names or artifact.hash in hashes:
                copied.append(artifact)

    single_skips = {}
    for family in group_families([*copied, *singles.values()]):
        copied_by_hash = {}
        for member in family.members:
            if member.artifact.id not in singles:
                copied_by_hash.setdefault(member.artifact.hash, member.artifact)
        for member in family.members:
            artifact = member.artifact
            if artifact.id not in singles:
                continue
            original = copied_by_hash.get(artifact.hash)
            if original is not None:
                single_skips[artifact.id] = f"copy of {_full_path(original)}"
            elif artifact.id != family.mainline.id:
                word = "copy" if member.relation == FamilyRelation.DUPLICATE else "older version"
                single_skips[artifact.id] = f"{word} of {_full_path(family.mainline)}"
    return single_skips


def _find_project_copies(projects: list[Unit], skips: dict[UUID, str]) -> list[tuple[Unit, Unit]]:
    """Projects whose files are all in a bigger or newer project, with that project."""

    def contents(project: Unit) -> set[str | None]:
        return {artifact.hash for artifact in project.members if artifact.id not in skips}

    def newest(project: Unit) -> float:
        return max(artifact.modified_at.timestamp() for artifact in project.members)

    def biggest_newest(project: Unit) -> tuple:
        return -len(contents(project)), -newest(project), project.root, project.folder

    order = sorted(projects, key=biggest_newest)
    originals: list[tuple[Unit, set[str | None]]] = []
    copies = []
    for project in order:
        hashes = contents(project)
        original = next((other for other, other_hashes in originals if hashes and hashes <= other_hashes), None)
        if original is None:
            originals.append((project, hashes))
        else:
            copies.append((project, original))
    return copies


class _Places:
    """Library paths in use, so new copies never take an existing one."""

    def __init__(self, library: LibraryState) -> None:
        self._library = library
        self._by_artifact = {entry.artifact_id: path for path, entry in library.manifest.items()}
        self._taken: set[PurePosixPath] = set()
        self._folders: set[PurePosixPath] = set()
        for path in [*library.files, *library.manifest]:
            self._take(path)

    def place(self, unit: Unit, kept: list[Artifact], topic: str, topic_source: TopicSource) -> list[PlannedFile]:
        base = self._find_base(unit, kept) or self._find_free(PurePosixPath(topic, unit.name), unit.is_single_file)
        planned = []
        for artifact in kept:
            target = self._by_artifact.get(artifact.id)
            if target is None:
                target = base if unit.is_single_file else self._find_free(base / unit.path_in_unit(artifact), True)
                self._take(target)
            planned.append(self._plan(artifact, target, base, topic, topic_source))
        return planned

    def _find_base(self, unit: Unit, kept: list[Artifact]) -> PurePosixPath | None:
        """Where the unit went last time: its folder, or the file for a single file."""
        for artifact in kept:
            path = self._by_artifact.get(artifact.id)
            if path is None or (unit.kind == UnitKind.FILES and not _is_code(artifact)):  # data can change units
                continue
            if unit.is_single_file:
                return path
            inner = unit.path_in_unit(artifact).parts
            if path.parts[-len(inner) :] == inner and len(path.parts) > len(inner):
                return PurePosixPath(*path.parts[: -len(inner)])
        return None

    def _find_free(self, path: PurePosixPath, is_file: bool) -> PurePosixPath:
        """`path`, or with -2, -3... before the extension if it's taken."""
        candidate = path
        number = 2
        while candidate in self._taken or candidate in self._folders:
            name = f"{path.stem}-{number}{path.suffix}" if is_file else f"{path.name}-{number}"
            candidate = path.with_name(name)
            number += 1
        return candidate

    def _take(self, path: PurePosixPath) -> None:
        self._taken.add(path)
        self._folders.update(path.parents)

    def _plan(
        self, artifact: Artifact, target: PurePosixPath, base: PurePosixPath, topic: str, topic_source: TopicSource
    ) -> PlannedFile:
        action, reason = self._choose_action(artifact, target)
        return PlannedFile(
            artifact_id=artifact.id,
            source=_full_path(artifact),
            hash=artifact.hash,
            action=action,
            reason=reason,
            unit=base,
            target=target,
            topic=topic,
            topic_source=topic_source,
        )

    def _choose_action(self, artifact: Artifact, target: PurePosixPath) -> tuple[PlanAction, str | None]:
        entry = self._library.manifest.get(target)
        if entry is None or entry.artifact_id != artifact.id:
            return PlanAction.COPY, None
        if entry.hash == artifact.hash:
            return PlanAction.KEEP, None
        current = self._library.hashes.get(target)
        if current is None:
            return PlanAction.SKIP, "you deleted the library copy"
        if current != entry.hash:
            return PlanAction.SKIP, "you edited the library copy"
        return PlanAction.UPDATE, None


def _is_code(artifact: Artifact) -> bool:
    return artifact.kind in CODE_KINDS


def _full_path(artifact: Artifact) -> Path:
    return artifact.root / artifact.relative_path
