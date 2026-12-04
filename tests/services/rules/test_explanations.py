import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.services.models.artifact import Artifact, ArtifactKind, ArtifactStatus
from app.services.models.settings import Topic
from app.services.rules.explanations import (
    HEAD_LINES,
    MAX_CHARS,
    MAX_LINE_LENGTH,
    TAIL_LINES,
    InvalidAnswerError,
    answer_schema,
    build_prompt,
    find_code,
    find_prompt_version,
    find_skip_reason,
    make_excerpt,
    read_answer,
)
from app.services.rules.redact import hide_secrets

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
TOPICS = [Topic(id="data-processing", description="Reading or reporting data", hints=["csv"])]


def make_artifact(**changes):
    artifact = Artifact(
        root=Path("/home/ana"),
        relative_path=Path("report.py"),
        size=100,
        modified_at=NOW,
        hash="ab12",
        kind=ArtifactKind.SCRIPT,
        language="Python",
        status_changed_at=NOW,
        first_seen=NOW,
    )
    return replace(artifact, **changes)


def answer(**changes):
    data = {
        "summary": "Sums sales per region",
        "usage": "python report.py sales.csv",
        "inputs": ["a CSV file"],
        "outputs": ["a report"],
        "topic": "data-processing",
        "evidence": [{"line": 1, "claim": "reads the CSV"}],
    }
    return json.dumps(data | changes)


EXCERPT = make_excerpt("import csv\nprint('hi')\n")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({}, None),
        ({"kind": ArtifactKind.WRAPPER}, None),
        ({"kind": ArtifactKind.SOURCE}, "only scripts, wrappers and notebooks are explained, this is source"),
        ({"sensitive_reason": "secret file name"}, "sensitive: secret file name"),
        ({"status": ArtifactStatus.DELETED}, "file is deleted"),
        ({"hash": None}, "file is too big"),
    ],
)
def test_skip_reason(changes, reason):
    assert find_skip_reason(make_artifact(**changes)) == reason


def test_big_notebook_is_explained():
    assert find_skip_reason(make_artifact(kind=ArtifactKind.NOTEBOOK, size=5 * 1024 * 1024)) is None


def test_notebook_code_is_its_code_cells_without_outputs():
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Sales\n"]},
            {"cell_type": "code", "source": ["import pandas as pd\n", "df = pd.read_csv('sales.csv')"], "outputs": []},
            {"cell_type": "code", "source": "", "outputs": []},
            {"cell_type": "code", "source": "df.plot()\n", "outputs": [{"data": {"image/png": "iVBORw0KG"}}]},
        ]
    }

    code = find_code(ArtifactKind.NOTEBOOK, json.dumps(notebook))

    assert code == "import pandas as pd\ndf = pd.read_csv('sales.csv')\n\ndf.plot()"


@pytest.mark.parametrize("text", ["not json", "[]", '{"cells": "x"}', '{"cells": [{"cell_type": "markdown"}]}'])
def test_notebook_without_code_has_none(text):
    assert find_code(ArtifactKind.NOTEBOOK, text) is None


def test_script_code_is_its_text():
    assert find_code(ArtifactKind.SCRIPT, "print('hi')\n") == "print('hi')\n"
    assert find_code(ArtifactKind.SCRIPT, "\n") is None


def test_notebook_prompt_says_only_code_cells_are_shown():
    artifact = make_artifact(relative_path=Path("eda.ipynb"), kind=ArtifactKind.NOTEBOOK)

    assert "File: eda.ipynb (Python notebook, its code cells only)" in build_prompt(artifact, EXCERPT, TOPICS)


def test_short_file_is_shown_whole_with_line_numbers():
    excerpt = make_excerpt("import csv\nprint('hi')")

    assert excerpt.code == "1| import csv\n2| print('hi')"
    assert not excerpt.is_cut


def test_long_file_shows_its_start_and_end():
    lines = [f"x{number} = {number}" for number in range(1, 501)]

    excerpt = make_excerpt("\n".join(lines))

    assert excerpt.shown_lines == set(range(1, HEAD_LINES + 1)) | set(range(501 - TAIL_LINES, 501))
    assert excerpt.is_cut


def test_long_lines_are_cut_and_the_excerpt_has_a_size_limit():
    excerpt = make_excerpt("\n".join("x" * 1000 for _ in range(100)))

    assert max(len(line) for line in excerpt.code.splitlines()) <= MAX_LINE_LENGTH + 6
    assert len(excerpt.code) <= MAX_CHARS


def test_prompt_has_the_topics_the_file_and_a_cut_note():
    excerpt = make_excerpt("\n".join(f"x = {number}" for number in range(500)))

    prompt = build_prompt(make_artifact(), excerpt, TOPICS)

    assert "data-processing: Reading or reporting data" in prompt
    assert "other:" in prompt
    assert "File: report.py (Python script)" in prompt
    assert f"Only {len(excerpt.shown_lines)} of its 500 lines are shown." in prompt


def test_schema_only_allows_the_topics():
    assert answer_schema(TOPICS)["properties"]["topic"]["enum"] == ["data-processing", "other"]


def test_prompt_version_changes_with_the_topics():
    other_topics = [*TOPICS, Topic(id="web", description="Web apps", hints=[])]

    assert find_prompt_version(TOPICS) == find_prompt_version(list(TOPICS))
    assert find_prompt_version(TOPICS) != find_prompt_version(other_topics)


def test_valid_answer_is_read():
    result = read_answer(answer(inputs=["a", "b", "c", "d"]), EXCERPT, TOPICS)

    assert result.summary == "Sums sales per region"
    assert result.inputs == ["a", "b", "c"]  # at most 3
    assert result.evidence[0].line == 1


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        answer(summary=""),
        answer(summary=None),
        answer(topic="cooking"),
        answer(evidence=[]),
        answer(evidence=[{"line": 99, "claim": "made up"}]),
        answer(evidence=[{"line": "1", "claim": "wrong type"}]),
        answer(inputs="a file"),
        answer(outputs=[1]),
    ],
    ids=[
        "not JSON",
        "not an object",
        "empty summary",
        "summary not text",
        "unknown topic",
        "no evidence",
        "line not in the file",
        "line not a number",
        "inputs not a list",
        "outputs not text",
    ],
)
def test_invalid_answer_is_refused(text):
    with pytest.raises(InvalidAnswerError):
        read_answer(text, EXCERPT, TOPICS)


def test_secrets_are_hidden_but_their_names_kept():
    text = 'API_KEY = "sk-1234567890"\nkey = AKIAABCDEFGHIJKLMNOP\nprint("hi")'

    assert hide_secrets(text) == 'API_KEY = "<hidden>"\nkey = <hidden>\nprint("hi")'


def test_private_key_blocks_are_hidden_whole():
    block = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\n-----END RSA " + "PRIVATE KEY-----"  # split for pre-commit

    assert hide_secrets(f"key = '''{block}'''") == "key = '''<hidden>'''"
