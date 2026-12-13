import os
import posixpath
import re
from pathlib import Path, PurePath, PurePosixPath
from uuid import UUID

from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.library import Unit, UnitKind
from app.services.rules.families import find_mainline
from app.services.rules.groups import find_groups

# Loose files of other kinds are only copied with code that names them, e.g. the CSV file a script reads
CODE_KINDS = {ArtifactKind.SCRIPT, ArtifactKind.WRAPPER, ArtifactKind.SOURCE, ArtifactKind.NOTEBOOK}

# Files that make their folder a project
PROJECT_FILES = {
    "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "package.json", "cargo.toml", "go.mod",
    "pom.xml", "build.gradle", "cmakelists.txt", "makefile", ".gitignore",
}  # fmt: skip
LICENSE_NAMES = {"license", "licence", "copying"}  # with any extension, or none

# What code mentions: files it runs, imports or reads
PYTHON_IMPORT = re.compile(r"^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)", re.MULTILINE)
PYTHON_FROM_IMPORT = re.compile(r"^\s*from\s+(\.*)([\w.]*)\s+import\s+(\([^)]*\)|[^\n#]*)", re.MULTILINE)
JS_IMPORT = re.compile(r"""(?:require\(|from\s+|import\s+)['"](\.{1,2}/[^'"]+)['"]""")
FILE_NAME = re.compile(
    r"""(?:^|(?<=[\s"'=(/\\]))((?:\.{1,2}[/\\])?(?:[\w.-]+[/\\])*[\w-][\w.-]*\.[a-z]\w{0,7})\b""",
    re.IGNORECASE,
)


def is_project_file(path: PurePath) -> bool:
    name = path.name.lower()
    return name in PROJECT_FILES or name.startswith("readme") or is_license(path)


def is_license(path: PurePath) -> bool:
    return path.name.lower().split(".")[0] in LICENSE_NAMES and path.suffix.lower() in ("", ".md", ".txt", ".rst")


def find_projects(artifacts: list[Artifact]) -> tuple[list[Unit], list[Artifact]]:
    """Projects, and the files in none of them.

    A project is the highest folder with a project file, so a repo with sub-packages stays whole.
    The watched folder itself is never a project.
    """
    marked = set()
    for artifact in artifacts:
        folder = artifact.relative_path.parent
        if is_project_file(artifact.relative_path) and folder != Path():
            marked.add((artifact.root, folder))

    members: dict[tuple[Path, Path], list[Artifact]] = {}
    loose = []
    for artifact in artifacts:
        project = _find_project(artifact, marked)
        if project is not None:
            members.setdefault(project, []).append(artifact)
        else:
            loose.append(artifact)

    projects = []
    for (root, folder), files in sorted(members.items()):
        files.sort(key=_by_path)
        projects.append(Unit(kind=UnitKind.PROJECT, name=folder.name, root=root, folder=folder, members=files))
    return projects, loose


def link_files(files: list[Artifact], texts: dict[UUID, str]) -> list[Unit]:
    """Loose code grouped with the files it runs, imports or reads, found by name in their `texts`.

    Code that shares a module is one unit. A data file goes with the newest code that names it, so two programs
    that read the same file stay apart.
    """
    by_path = {(artifact.root, artifact.relative_path.as_posix().lower()): artifact for artifact in files}
    by_id = {artifact.id: artifact for artifact in files if artifact.kind in CODE_KINDS}
    links = []
    readers: dict[UUID, list[Artifact]] = {}
    for artifact in by_id.values():
        text = texts.get(artifact.id)
        if text is None:
            continue
        folder = PurePosixPath(artifact.relative_path.parent.as_posix())
        for mention in find_mentions(artifact.language, text):
            path = posixpath.normpath((folder / mention).as_posix()).lower()
            target = by_path.get((artifact.root, path))
            if target is None or target.id == artifact.id:
                continue
            if target.id in by_id:
                links.append((artifact.id, target.id))
            elif target.kind != ArtifactKind.BINARY and not is_project_file(target.relative_path):
                readers.setdefault(target.id, []).append(artifact)

    read_by: dict[UUID, list[Artifact]] = {}
    for artifact in files:
        if artifact.id in readers:
            read_by.setdefault(find_mainline(readers[artifact.id]).id, []).append(artifact)

    linked = {target for _, target in links}
    units = []
    for group in find_groups(by_id, links):
        data = [artifact for artifact_id in group for artifact in read_by.get(artifact_id, [])]
        units.append(_files_unit([by_id[artifact_id] for artifact_id in group], data, linked))
    return sorted(units, key=lambda unit: (unit.root, unit.folder, unit.name))


def find_mentions(language: str | None, text: str) -> list[str]:
    """Paths, relative to the file's folder, of files it may run, import or read. Most won't exist."""
    mentions = [match.replace("\\", "/") for match in FILE_NAME.findall(text)]
    if language == "Python":
        for match in PYTHON_IMPORT.finditer(text):
            for module in match.group(1).split(","):
                mentions += _module_files(module.strip().replace(".", "/"))
        for match in PYTHON_FROM_IMPORT.finditer(text):
            dots, module, names = match.groups()
            package = "/".join([".."] * (len(dots) - 1) + ([module.replace(".", "/")] if module else []))
            if module:
                mentions += _module_files(package)
            for name in names.strip("()").split(","):
                words = name.split()
                if words and words[0].isidentifier():
                    mentions += _module_files(posixpath.join(package, words[0]))
    if language in ("JavaScript", "TypeScript"):
        for path in JS_IMPORT.findall(text):
            mentions += [path, f"{path}.js", f"{path}.ts", f"{path}/index.js"]
    return mentions


def _module_files(path: str) -> list[str]:
    return [f"{path}.py", f"{path}/__init__.py"]


def _find_project(artifact: Artifact, marked: set[tuple[Path, Path]]) -> tuple[Path, Path] | None:
    """The highest marked folder above the file."""
    for folder in reversed(artifact.relative_path.parents[:-1]):  # without the root itself
        if (artifact.root, folder) in marked:
            return artifact.root, folder
    return None


def _files_unit(code: list[Artifact], data: list[Artifact], linked: set[UUID]) -> Unit:
    """Named after the file that runs the others: one nothing links to, wrappers first."""
    code = sorted(code, key=_by_path)
    members = sorted([*code, *data], key=_by_path)
    entries = [artifact for artifact in code if artifact.id not in linked] or code
    entry = min(entries, key=lambda artifact: artifact.kind != ArtifactKind.WRAPPER)
    folder = Path(os.path.commonpath([artifact.relative_path.parent for artifact in members]))
    name = entry.relative_path.name if len(members) == 1 else entry.relative_path.stem
    return Unit(kind=UnitKind.FILES, name=name, root=entry.root, folder=folder, members=members)


def _by_path(artifact: Artifact) -> str:
    """The same order on every OS: Windows paths compare without case."""
    return artifact.relative_path.as_posix()
