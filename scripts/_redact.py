"""Redaction shared by the log writer and the packaging check.

A transcript that leaks an API key is worse than no transcript: it is scored, it
gets uploaded, and it can be read by graders. Everything that writes text into the
submission goes through `redact()` first.
"""
from __future__ import annotations

import re
from pathlib import Path

# Patterns that look like credentials even when they are not in .env.
PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),          # OpenAI style
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),         # Google API keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),      # GitHub tokens
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),   # Slack
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{16,}"),
]
REPLACEMENT = "[REDACTED]"
MIN_SECRET_LENGTH = 16


def env_secrets(env_path: Path) -> list[str]:
    """Every non-trivial value in a .env file, used to redact exact matches."""
    if not env_path.is_file():
        return []
    secrets = []
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if len(value) >= MIN_SECRET_LENGTH:
            secrets.append(value)
    return secrets


def redact(text: str, secrets: list[str] | None = None) -> str:
    """Replace known secret values and anything shaped like a key."""
    if not text:
        return text
    for secret in sorted(secrets or [], key=len, reverse=True):
        if secret:
            text = text.replace(secret, REPLACEMENT)
    for pattern in PATTERNS:
        text = pattern.sub(REPLACEMENT, text)
    return text


def contains_secret(data: bytes, secrets: list[str]) -> str | None:
    """Return the first secret found in a blob, or None. Never returns the secret itself."""
    for secret in secrets:
        if not secret:
            continue
        if secret.encode("utf-8") in data:
            return "a configured secret"
    for pattern in PATTERNS:
        if pattern.search(data.decode("utf-8", errors="replace")):
            return "text shaped like an API key"
    return None
