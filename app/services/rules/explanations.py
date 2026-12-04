import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus
from app.services.models.explanation import Answer, Evidence
from app.services.models.settings import Topic
from app.services.rules.topics import with_other

# The files people run, and the biggest of each that's explained
MAX_FILE_SIZES = {
    ArtifactKind.SCRIPT: 1024 * 1024,  # bigger "scripts" are generated or bundled code
    ArtifactKind.WRAPPER: 1024 * 1024,
    ArtifactKind.NOTEBOOK: 20 * 1024 * 1024,  # outputs like plots make them big, but only the code is read
}
EXPLAINED_KINDS = set(MAX_FILE_SIZES)

# What the model sees: ~2k tokens at most, so a 4k context fits it and the answer
HEAD_LINES = 150
TAIL_LINES = 30  # the main block is often at the end
MAX_LINE_LENGTH = 200
MAX_CHARS = 8000

MAX_ITEMS = 3  # per list in the answer
MAX_SUMMARY_LENGTH = 300

PROMPT = """You describe one file from someone's computer, so they remember what it does.
Use only what the code shows. If something isn't clear, leave it out.

Answer in JSON:
- summary: what it does, one sentence, at most 25 words
- usage: the command to run it, or "" if it isn't clear
- inputs: what it reads, e.g. files, arguments, typed input (at most 3, a few words each)
- outputs: what it writes, prints or changes (at most 3, a few words each)
- topic: the best fit from this list
{topics}
- evidence: 1 to 3 line numbers that show what it does, each with a few words

File: {name} ({description})
{cut_note}
{code}"""


class InvalidAnswerError(Exception):
    """The AI's answer doesn't have the right shape, or points at lines that aren't there."""


@dataclass(frozen=True, kw_only=True)
class Excerpt:
    """The part of a file the model sees, with line numbers."""

    code: str  # e.g. "1| import sys"
    shown_lines: set[int]
    line_count: int

    @property
    def is_cut(self) -> bool:
        return len(self.shown_lines) < self.line_count


def find_skip_reason(artifact: Artifact) -> str | None:
    """Why this artifact is never explained. `None` if it will be."""
    max_size = MAX_FILE_SIZES.get(artifact.kind)
    if max_size is None:
        return f"only scripts, wrappers and notebooks are explained, this is {artifact.kind}"
    if artifact.sensitive_reason is not None:
        return f"sensitive: {artifact.sensitive_reason}"
    if artifact.status != ArtifactStatus.ACTIVE:
        return f"file is {artifact.status}"
    if artifact.hash is None or artifact.size > max_size:
        return "file is too big"
    return None


def find_code(kind: ArtifactKind, text: str) -> str | None:
    """What the model reads: a notebook's code cells joined in order, the whole text otherwise.

    `None` if there's no code, e.g. a broken or empty notebook.
    """
    if kind != ArtifactKind.NOTEBOOK:
        return text if text.strip() else None
    try:
        notebook = json.loads(text)
    except json.JSONDecodeError:
        return None
    cells = notebook.get("cells") if isinstance(notebook, dict) else None

    sources = []
    for cell in cells if isinstance(cells, list) else []:
        source = cell.get("source", "") if isinstance(cell, dict) and cell.get("cell_type") == "code" else ""
        if isinstance(source, list):
            source = "".join(line for line in source if isinstance(line, str))
        if isinstance(source, str) and source.strip():
            sources.append(source.strip("\n"))
    return "\n\n".join(sources) or None


def make_excerpt(text: str) -> Excerpt:
    """The first lines and the last few, each cut to `MAX_LINE_LENGTH`, at most `MAX_CHARS` in all."""
    lines = text.splitlines()
    head = list(range(1, min(HEAD_LINES, len(lines)) + 1))
    tail = list(range(max(len(lines) - TAIL_LINES, HEAD_LINES) + 1, len(lines) + 1))

    shown = []
    used = 0
    for number in head + tail:
        line = f"{number}| {lines[number - 1][:MAX_LINE_LENGTH]}"
        if used + len(line) > MAX_CHARS:
            break
        shown.append((number, line))
        used += len(line) + 1
    return Excerpt(
        code="\n".join(line for _, line in shown),
        shown_lines={number for number, _ in shown},
        line_count=len(lines),
    )


def build_prompt(artifact: Artifact, excerpt: Excerpt, topics: list[Topic]) -> str:
    topic_lines = "\n".join(f"  - {topic.id}: {topic.description}" for topic in with_other(topics))
    cut_note = ""
    if excerpt.is_cut:
        cut_note = f"Only {len(excerpt.shown_lines)} of its {excerpt.line_count} lines are shown."
    description = " ".join(part for part in (artifact.language, artifact.kind.value) if part)
    if artifact.kind == ArtifactKind.NOTEBOOK:
        description += ", its code cells only"
    return PROMPT.format(
        topics=topic_lines,
        name=artifact.relative_path.name,
        description=description,
        cut_note=cut_note,
        code=excerpt.code,
    )


def answer_schema(topics: list[Topic]) -> dict[str, Any]:
    """The JSON shape Ollama makes the model follow."""
    text_list = {"type": "array", "items": {"type": "string"}, "maxItems": MAX_ITEMS}
    evidence = {
        "type": "object",
        "properties": {"line": {"type": "integer"}, "claim": {"type": "string"}},
        "required": ["line", "claim"],
    }
    properties = {
        "summary": {"type": "string"},
        "usage": {"type": "string"},
        "inputs": text_list,
        "outputs": text_list,
        "topic": {"type": "string", "enum": [topic.id for topic in with_other(topics)]},
        "evidence": {"type": "array", "items": evidence, "minItems": 1, "maxItems": MAX_ITEMS},
    }
    return {"type": "object", "properties": properties, "required": list(properties)}


def find_prompt_version(topics: list[Topic]) -> str:
    """Changes with the prompt, the topics or the excerpt limits, so old explanations are redone."""
    parts = [PROMPT, json.dumps([[topic.id, topic.description] for topic in topics])]
    parts.append(f"{HEAD_LINES} {TAIL_LINES} {MAX_LINE_LENGTH} {MAX_CHARS}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def read_answer(text: str, excerpt: Excerpt, topics: list[Topic]) -> Answer:
    """Check the AI's answer once. Raises `InvalidAnswerError` with the first problem found."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise InvalidAnswerError(f"not JSON: {error}") from error
    if not isinstance(data, dict):
        raise InvalidAnswerError("not a JSON object")

    summary = _require_text(data, "summary").strip()
    if not summary or len(summary) > MAX_SUMMARY_LENGTH:
        raise InvalidAnswerError(f"summary must be 1 to {MAX_SUMMARY_LENGTH} characters")
    topic = _require_text(data, "topic")
    if topic not in {topic.id for topic in with_other(topics)}:
        raise InvalidAnswerError(f"unknown topic {topic!r}")

    evidence = [_read_evidence(item, excerpt) for item in _require_list(data, "evidence")[:MAX_ITEMS]]
    if not evidence:
        raise InvalidAnswerError("no evidence lines")
    return Answer(
        summary=summary,
        usage=_require_text(data, "usage").strip(),
        inputs=[_require_item_text(item, "inputs") for item in _require_list(data, "inputs")[:MAX_ITEMS]],
        outputs=[_require_item_text(item, "outputs") for item in _require_list(data, "outputs")[:MAX_ITEMS]],
        topic=topic,
        evidence=evidence,
    )


def _read_evidence(item: Any, excerpt: Excerpt) -> Evidence:
    if not isinstance(item, dict) or not isinstance(item.get("line"), int) or not isinstance(item.get("claim"), str):
        raise InvalidAnswerError("evidence items need a line number and a claim")
    if item["line"] not in excerpt.shown_lines:
        raise InvalidAnswerError(f"evidence line {item['line']} isn't in the file")
    return Evidence(line=item["line"], claim=item["claim"].strip())


def _require_text(data: dict[str, Any], name: str) -> str:
    if not isinstance(data.get(name), str):
        raise InvalidAnswerError(f"{name} must be text")
    return data[name]


def _require_list(data: dict[str, Any], name: str) -> list[Any]:
    if not isinstance(data.get(name), list):
        raise InvalidAnswerError(f"{name} must be a list")
    return data[name]


def _require_item_text(item: Any, name: str) -> str:
    if not isinstance(item, str):
        raise InvalidAnswerError(f"{name} must be a list of text")
    return item.strip()
