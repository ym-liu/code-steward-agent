from pathlib import PurePath

import pytest

from app.services.models.artifact import ArtifactKind
from app.services.rules.classify import classify

TRAIN = b"""import sys

def main():
    print(sys.argv)

if __name__ == "__main__":
    main()
"""
MODULE = b"def add(a, b):\n    return a + b\n"
LAUNCHER = b"@echo off\nREM start the trainer\npython train.py --epochs 10\n"
NOTEBOOK = b'{"cells": [], "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python"}}}'
LONG_SHELL = b"#!/bin/bash\n" + b"".join(f"echo step {n}\n".encode() for n in range(30))


@pytest.mark.parametrize(
    ("name", "head", "kind", "language"),
    [
        ("train.py", TRAIN, ArtifactKind.SCRIPT, "Python"),
        ("utils.py", MODULE, ArtifactKind.SOURCE, "Python"),
        ("run.bat", LAUNCHER, ArtifactKind.WRAPPER, "Batch"),
        ("build.sh", LONG_SHELL, ArtifactKind.SCRIPT, "Shell"),
        ("go.sh", b"#!/bin/sh\ncd /opt/app && python main.py\n", ArtifactKind.WRAPPER, "Shell"),
        ("gpu.sh", b"#!/bin/sh\nCUDA=0 nohup python train.py &\n", ArtifactKind.WRAPPER, "Shell"),
        ("copy.sh", b"#!/bin/sh\nmkdir -p out\ncp src/*.py out\n", ArtifactKind.SCRIPT, "Shell"),
        (
            "launch.py",
            b"import subprocess\nsubprocess.run(['java', '-jar', 'a.jar'])\n",
            ArtifactKind.WRAPPER,
            "Python",
        ),
        ("deploy", b"#!/usr/bin/env python3\nprint('hi')\n" + MODULE * 10, ArtifactKind.SCRIPT, "Python"),
        ("Main.java", b"public class Main {}", ArtifactKind.SOURCE, "Java"),
        ("tool.exe", b"MZ\x90\x00", ArtifactKind.BINARY, None),
        ("tool", b"\x7fELF\x02\x01", ArtifactKind.BINARY, None),
        ("settings.yaml", b"debug: true\n", ArtifactKind.CONFIG, None),
        ("requirements.txt", b"fastapi\n", ArtifactKind.CONFIG, None),
        ("README", b"# Tools\n", ArtifactKind.DOCUMENTATION, None),
        ("notes.md", b"# Notes\n", ArtifactKind.DOCUMENTATION, None),
        ("data.csv", b"a,b\n1,2\n", ArtifactKind.DATA, None),
        ("photo.png", b"\x89PNG\r\n\x1a\n\x00", ArtifactKind.DATA, None),
        ("blob", b"\x00\x01\x02", ArtifactKind.DATA, None),
        ("mystery", b"hello there", ArtifactKind.UNKNOWN, None),
        ("eda.ipynb", NOTEBOOK, ArtifactKind.NOTEBOOK, "Python"),
        ("eda.ipynb", b'{"cells": [{"cell_type": "code"', ArtifactKind.NOTEBOOK, None),
    ],
)
def test_kind_and_language(name, head, kind, language):
    result = classify(PurePath(name), head)

    assert (result.kind, result.language) == (kind, language)
    assert result.reasons
    assert 0 < result.confidence <= 1


def test_character_cut_off_at_the_end_is_still_text():
    head = ("# résumé\n" * 3).encode()[:-2] + "é".encode()[:1]

    assert classify(PurePath("notes.md"), head).kind == ArtifactKind.DOCUMENTATION


@pytest.mark.parametrize(
    ("name", "head", "reason"),
    [
        (".env", b"DEBUG=1\n", "secret file name"),
        ("id_rsa", b"...", "secret file name"),
        ("server.pem", b"...", "secret file name"),
        ("deploy.py", b"API_KEY = 'sk-1234567890abcdef'\n", "contains a password or key"),
        ("notes.md", b"-----BEGIN RSA " + b"PRIVATE KEY-----\n", "contains a private key"),  # split for pre-commit
        ("app.ini", b"[app]\nname = demo\n", "config file, sensitive by default"),
    ],
)
def test_sensitive_files(name, head, reason):
    assert classify(PurePath(name), head).sensitive_reason == reason


@pytest.mark.parametrize(
    "line",
    [
        'password = request.form["password"]',
        "password = request.form.get('password')\r",
        "const password = req.body.password;",
        "secret = process.env.SECRET",
        'api_key = os.environ["API_KEY"]',
        "passwd = getpass.getpass()",
        "password = sys.argv[1]",
        "password = args.password",
    ],
)
def test_code_that_reads_a_secret_isnt_sensitive(line):
    assert classify(PurePath("login.py"), f"{line}\nnext_line = 1\n".encode()).sensitive_reason is None


@pytest.mark.parametrize(
    "line",
    [
        'password = os.getenv("PASSWORD", "hunter22")',
        'password = request.form["password"] or "hunter22"',
        'const secret = process.env.SECRET || "hunter22";',
        "password = request1234",
        'password = "request.form"',
        "PASSWORD=hunter22",
    ],
)
def test_secrets_next_to_code_that_reads_one_are_still_found(line):
    assert classify(PurePath("login.py"), f"{line}\n".encode()).sensitive_reason == "contains a password or key"


def test_plain_code_is_not_sensitive():
    assert classify(PurePath("train.py"), TRAIN).sensitive_reason is None
