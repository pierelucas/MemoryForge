"""Redact strings that look like credentials before anything is stored.

False positives are acceptable: a stray ``[redacted]`` in a note costs less
than a token in the database, the vault, an export, a backup, or a model call.
"""

from __future__ import annotations

import re

MARK = "[redacted]"

# Names that carry a secret when they are assigned a value. Matched as a
# whole word or as the tail of an env-style name such as OPENAI_API_KEY.
_SECRET_NAME = (
    r"(?:api[_-]?key|apikey|access[_-]?key|secret(?:[_-]?key)?|client[_-]?secret|"
    r"token|auth[_-]?token|access[_-]?token|refresh[_-]?token|password|passwd|pwd|"
    r"authorization|private[_-]?key)"
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # PEM blocks first, so the key body is gone before other rules run.
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), MARK),
    # Authorization headers, before the generic name = value rule.
    (re.compile(r"(?i)\bbearer\s+[a-z0-9._\-~+/]{12,}=*"), "Bearer " + MARK),
    # name = value, name: value, NAME_API_KEY=value, "token": "value"
    (
        re.compile(
            r"(?i)(?<![A-Za-z0-9])((?:[A-Za-z0-9]+[_-])*" + _SECRET_NAME + r")"
            r"([\"']?\s*[:=]\s*)(?!\[redacted\]|Bearer \[redacted\])[\"']?[^\s\"',;]+[\"']?"
        ),
        r"\1\2" + MARK,
    ),
    # Credentials inside a URL: scheme://user:password@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s/:@]+):[^\s/@]+@"), r"\1:" + MARK + "@"),
    # Provider token shapes. Hyphens and underscores are part of the token.
    (re.compile(r"\bsk-(?:proj-|ant-|svcacct-|admin-)?[A-Za-z0-9_\-]{16,}"), MARK),
    (re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{10,}\b"), MARK),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), MARK),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), MARK),
    (re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b"), MARK),
    (re.compile(r"\bxai-[A-Za-z0-9]{10,}\b"), MARK),
    (re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}\b"), MARK),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), MARK),
    (re.compile(r"\bAIza[A-Za-z0-9_\-]{30,}\b"), MARK),
    (re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"), MARK),
    (re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"), MARK),
    # JSON Web Tokens: three base64url parts, the first two start with eyJ.
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), MARK),
]


def redact(text: str) -> str:
    cleaned = text
    for pattern, replacement in _PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned.strip()


def contains_secret(text: str) -> bool:
    """True when redaction would change the text."""
    return redact(text) != (text or "").strip()
