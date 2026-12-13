import re
from pathlib import PurePath

from app.services.models.artifact import ArtifactKind

# Files that hold secrets by their name alone
SECRET_NAMES = re.compile(
    r"""^(?:
        \.env(?:\..+)?
        | id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?
        | \.netrc | \.npmrc | \.pypirc | \.pgpass
        | credentials(?:\..+)?
        | secrets?(?:\..+)?
    )$""",
    re.IGNORECASE | re.VERBOSE,
)
SECRET_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".keystore", ".jks", ".kdbx"}

# Code that reads a secret from somewhere instead of holding it, e.g. `request.form["password"]`. Must be the whole
# value: in `os.getenv("PASSWORD", "hunter22")`, the default is a secret
READS_SECRET = r"""
    (?:request|req|os|sys|process|args|getenv|getpass|input)\b [\w.]*
    (?: (?: \([^\n(),]*\) | \[[^\n\[\],]*\] ) [\w.]* )*
    [ \t;]* (?:\r?\n|\Z)
"""

# Secrets written in a file, e.g. `password = "hunter22"`. `keep` is what redact.py leaves in place
SECRET_CONTENT = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:.*?-----END [A-Z ]*PRIVATE KEY-----)?", re.DOTALL),
        "contains a private key",
    ),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "contains an AWS access key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), "contains a GitHub token"),
    (
        re.compile(
            rf"""(?P<keep>\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b
                \s*[:=]\s*+(?!{READS_SECRET})['"]?)[^\s'"]{{6,}}""",
            re.IGNORECASE | re.VERBOSE,
        ),
        "contains a password or key",
    ),
]


def find_sensitive_reason(path: PurePath, kind: ArtifactKind, text: str | None) -> str | None:
    """Why this file must never be copied to the library or shown to AI. `None` if it's not sensitive.

    Config files are sensitive by default: they often hold passwords or private paths.
    """
    if SECRET_NAMES.match(path.name) or path.suffix.lower() in SECRET_EXTENSIONS:
        return "secret file name"
    if text is not None:
        for pattern, reason in SECRET_CONTENT:
            if pattern.search(text):
                return reason
    if kind == ArtifactKind.CONFIG:
        return "config file, sensitive by default"
    return None
