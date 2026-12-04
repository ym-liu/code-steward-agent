import re
from dataclasses import dataclass, field, replace
from pathlib import PurePath

from app.services.models.artifact import ArtifactKind
from app.services.rules.sensitive import find_sensitive_reason

CLASSIFIER_VERSION = 4  # raise when the rules change, so older results are redone
HEAD_SIZE = 8192  # bytes of each file the rules look at

# Code, by extension
LANGUAGES = {
    ".py": "Python",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".bat": "Batch",
    ".cmd": "Batch",
    ".ps1": "PowerShell",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".rb": "Ruby",
    ".pl": "Perl",
    ".r": "R",
    ".lua": "Lua",
    ".php": "PHP",
    ".sql": "SQL",
    ".java": "Java",
    ".kt": "Kotlin",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".go": "Go",
    ".rs": "Rust",
    ".swift": "Swift",
    ".m": "MATLAB",
}

# A Jupyter notebook's language, in its metadata. Often past the first bytes, after the cells
NOTEBOOK_LANGUAGE = re.compile(r'"kernelspec"\s*:\s*\{[^}]*"language"\s*:\s*"([^"]+)"')
NOTEBOOK_LANGUAGES = {"python": "Python", "r": "R", "julia": "Julia", "javascript": "JavaScript", "scala": "Scala"}

# Code, by the program in the shebang, e.g. #!/usr/bin/env python3
SHEBANG_LANGUAGES = {
    "python": "Python",
    "sh": "Shell",
    "bash": "Shell",
    "zsh": "Shell",
    "node": "JavaScript",
    "ruby": "Ruby",
    "perl": "Perl",
    "rscript": "R",
    "pwsh": "PowerShell",
}

# Languages whose files are run directly. The others are scripts only with a main entry point
SHELL_LANGUAGES = {"Shell", "Batch", "PowerShell"}

# Entry points that make a file a script, per language
ENTRY_POINTS = {
    "Python": re.compile(r"""^if\s+__name__\s*==\s*['"]__main__['"]""", re.MULTILINE),
    "JavaScript": re.compile(r"require\.main\s*===\s*module"),
    "Ruby": re.compile(r"__FILE__\s*==\s*\$0"),
    "R": re.compile(r"commandArgs\("),
    "Perl": re.compile(r"@ARGV"),
}

# A line that runs another program or script, e.g. `python train.py` or `java -jar app.jar`
RUNS_PROGRAM = re.compile(
    r"""
        (?:^|[;&|(`]\s*)                           # where a command starts, not an argument like `cp a.py out/`
        (?:(?:sudo|nohup|time|env)\s+|\w+=\S*\s+)*  # e.g. `sudo` or `DEBUG=1` before the command
        (?:
            (?:python3?|py|node|ruby|perl|rscript|bash|sh|pwsh|powershell)\s+\S+
            | java\s+(?:-jar\s+)?\S+
            | (?:exec|call|start)\s+\S+
            | \.{1,2}[/\\]\S+
            | \S+\.(?:exe|py|sh|bat|cmd|ps1|jar|js)\b
        )
        | subprocess\.\w+\(
        | os\.system\(
    """,
    re.IGNORECASE | re.VERBOSE,
)
WRAPPER_MAX_LINES = 15  # meaningful lines, without comments and blanks

BINARY_EXTENSIONS = {".exe", ".dll", ".so", ".dylib", ".jar", ".class", ".pyc", ".o", ".a", ".lib", ".wasm"}
# Magic bytes at the start of compiled programs
BINARY_MAGIC = [b"\x7fELF", b"MZ", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\x00asm"]

DOCUMENT_EXTENSIONS = {".md", ".rst", ".txt", ".adoc", ".pdf", ".doc", ".docx", ".odt", ".rtf", ".html", ".htm"}
DOCUMENT_NAMES = {"readme", "license", "licence", "changelog", "contributing", "authors", "notice", "copying"}

CONFIG_EXTENSIONS = {".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env", ".properties"}
CONFIG_NAMES = {
    "package.json",
    "tsconfig.json",
    "dockerfile",
    "makefile",
    "requirements.txt",
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
    ".npmrc",
    ".pypirc",
    ".netrc",
}

DATA_EXTENSIONS = {
    ".csv", ".tsv", ".json", ".jsonl", ".xml", ".parquet", ".feather", ".xlsx", ".xls", ".sqlite", ".sqlite3", ".db",
    ".npy", ".npz", ".pkl", ".h5", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".zip", ".tar", ".gz", ".7z",
}  # fmt: skip


@dataclass(frozen=True, kw_only=True)
class Classification:
    kind: ArtifactKind
    language: str | None = None  # for code, e.g. Python
    confidence: float  # 0 to 1
    reasons: list[str] = field(default_factory=list)  # why, e.g. "extension .py", "has a main entry point"
    sensitive_reason: str | None = None  # why it may hold secrets, None if it doesn't


def classify(path: PurePath, head: bytes) -> Classification:
    """What kind of file this is and whether it's sensitive, from its name and its first `HEAD_SIZE` bytes."""
    text = decode_text(head)
    result = _classify_kind(path, head, text)
    return replace(result, sensitive_reason=find_sensitive_reason(path, result.kind, text))


def _classify_kind(path: PurePath, head: bytes, text: str | None) -> Classification:
    name = path.name.lower()
    suffix = path.suffix.lower()
    stem = path.stem.lower()

    # Check: Compiled program
    if suffix in BINARY_EXTENSIONS or any(head.startswith(magic) for magic in BINARY_MAGIC):
        return Classification(kind=ArtifactKind.BINARY, confidence=0.9, reasons=["compiled program"])

    # Check: Notebook, code in cells
    if suffix == ".ipynb":
        return _classify_notebook(text)

    # Check: Code
    language, reason = _find_language(suffix, text)
    if language is not None:
        return _classify_code(language, reason, text)

    # Check: Other text and data files
    if name in CONFIG_NAMES or suffix in CONFIG_EXTENSIONS or name.startswith(".env"):
        return Classification(kind=ArtifactKind.CONFIG, confidence=0.9, reasons=["config file name"])
    if suffix in DOCUMENT_EXTENSIONS or stem in DOCUMENT_NAMES:
        return Classification(kind=ArtifactKind.DOCUMENTATION, confidence=0.8, reasons=["document file name"])
    if suffix in DATA_EXTENSIONS:
        return Classification(kind=ArtifactKind.DATA, confidence=0.8, reasons=["data file name"])
    if text is None:
        return Classification(kind=ArtifactKind.DATA, confidence=0.5, reasons=["binary content"])
    return Classification(kind=ArtifactKind.UNKNOWN, confidence=0.3, reasons=["no rule matched"])


def _classify_notebook(text: str | None) -> Classification:
    match = NOTEBOOK_LANGUAGE.search(text or "")
    if match is None:
        reasons = ["extension .ipynb", "language not in the first bytes"]
        return Classification(kind=ArtifactKind.NOTEBOOK, confidence=0.9, reasons=reasons)
    kernel_language = match.group(1)
    language = NOTEBOOK_LANGUAGES.get(kernel_language.lower(), kernel_language)
    reasons = ["extension .ipynb", f"kernel language {kernel_language}"]
    return Classification(kind=ArtifactKind.NOTEBOOK, language=language, confidence=0.9, reasons=reasons)


def _classify_code(language: str, reason: str, text: str | None) -> Classification:
    """Code is a wrapper, a script or source, in that order."""
    text = text or ""
    lines = _meaningful_lines(text)
    is_runnable = language in SHELL_LANGUAGES or text.startswith("#!")

    # Check: Wrapper, a short script that runs another program
    if (is_runnable or language == "Python") and _is_short_launcher(lines):
        reasons = [reason, f"{len(lines)} lines that run another program"]
        return Classification(kind=ArtifactKind.WRAPPER, language=language, confidence=0.7, reasons=reasons)

    # Check: Script, run directly
    if is_runnable:
        reasons = [reason, "shebang" if text.startswith("#!") else f"{language} is run directly"]
        return Classification(kind=ArtifactKind.SCRIPT, language=language, confidence=0.85, reasons=reasons)
    entry_point = ENTRY_POINTS.get(language)
    if entry_point is not None and entry_point.search(text):
        reasons = [reason, "has a main entry point"]
        return Classification(kind=ArtifactKind.SCRIPT, language=language, confidence=0.8, reasons=reasons)

    # Check: Source, part of a bigger program
    reasons = [reason, "no entry point"]
    return Classification(kind=ArtifactKind.SOURCE, language=language, confidence=0.6, reasons=reasons)


def _find_language(suffix: str, text: str | None) -> tuple[str | None, str]:
    if suffix in LANGUAGES:
        return LANGUAGES[suffix], f"extension {suffix}"
    if text is not None and text.startswith("#!"):
        program = re.split(r"[\s/]", text.splitlines()[0].removeprefix("#!").replace("env ", ""))
        for word in program:
            language = SHEBANG_LANGUAGES.get(re.sub(r"[\d.]+$", "", word.lower()))
            if language is not None:
                return language, f"shebang {word}"
    return None, ""


def _is_short_launcher(lines: list[str]) -> bool:
    return 0 < len(lines) <= WRAPPER_MAX_LINES and any(RUNS_PROGRAM.search(line) for line in lines)


def _meaningful_lines(text: str) -> list[str]:
    """Lines that do something: no blanks, comments or `@echo off`."""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(("#", "//", "REM ", "rem ", "::", "@echo")):
            lines.append(stripped)
    return lines


def decode_text(head: bytes) -> str | None:
    """The text, `None` if it's binary (has a NUL byte or isn't UTF-8)."""
    if b"\x00" in head:
        return None
    try:
        return head.decode("utf-8")
    except UnicodeDecodeError as error:
        if error.start >= len(head) - 3:  # a character cut off at the end of the head
            return head[: error.start].decode("utf-8")
        return None
