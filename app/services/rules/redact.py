import re

from app.services.rules.sensitive import SECRET_CONTENT

HIDDEN = "<hidden>"


def hide_secrets(text: str) -> str:
    """Replace passwords, keys and tokens with `<hidden>`, e.g. `password = "<hidden>"`."""
    for pattern, _reason in SECRET_CONTENT:
        text = pattern.sub(_hide, text)
    return text


def _hide(match: re.Match[str]) -> str:
    keep = match.group("keep") if "keep" in match.re.groupindex else ""
    return keep + HIDDEN
