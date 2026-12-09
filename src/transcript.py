"""Append turns to log.txt, the transcript the submission is scored on.

One copy of the entry format, used by the CLI (`scripts/log_turn.py`) and by the
runners themselves, so an agent run is recorded even when nobody remembers to
write a log line by hand.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _redact import env_secrets, redact  # noqa: E402

DEFAULT_LOG = ROOT / "log.txt"
TITLE_LIMIT = 80
OFF_VALUES = {"0", "false", "no", "off"}


def enabled() -> bool:
    """Runs log themselves by default; tests and throwaway runs set AGENT_TRANSCRIPT=0."""
    return os.environ.get("AGENT_TRANSCRIPT", "").strip().lower() not in OFF_VALUES


def git_branch() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _title(prompt: str) -> str:
    line = " ".join((prompt or "turn").split())
    return line[:TITLE_LIMIT]


def build_entry(
    *,
    tool: str,
    prompt: str = "",
    summary: str = "",
    actions: list[str] | None = None,
    session_start: bool = False,
    secrets: list[str] | None = None,
    branch: str | None = None,
    now: datetime | None = None,
) -> str:
    """The text of one log entry, already redacted."""
    timestamp = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    branch = branch if branch is not None else git_branch()
    heading = "SESSION START" if session_start else redact(_title(prompt), secrets)
    lines = [f"## [{timestamp}] {heading}", ""]

    if not session_start:
        lines += [
            "User Prompt (verbatim, secrets redacted):",
            redact(prompt, secrets),
            "",
            "Agent Response Summary:",
            redact(summary, secrets),
            "",
            "Actions:",
        ]
        for action in actions or ["none recorded"]:
            lines.append(f"* {redact(action, secrets)}")
        lines.append("")

    lines += [
        "Context:",
        f"tool={tool}",
        f"branch={branch}",
        f"repo_root={ROOT}",
        "worktree=main",
        "parent_agent=none",
        "",
    ]
    return "\n".join(lines)


def append_entry(
    *,
    tool: str,
    prompt: str = "",
    summary: str = "",
    actions: list[str] | None = None,
    path: Path | str | None = None,
    session_start: bool = False,
    now: datetime | None = None,
) -> Path:
    """Write one entry, appending only. Returns the file it would write."""
    target = Path(path) if path else DEFAULT_LOG
    if not enabled():
        return target
    entry = build_entry(
        tool=tool,
        prompt=prompt,
        summary=summary,
        actions=actions,
        session_start=session_start,
        secrets=env_secrets(ROOT / ".env"),
        now=now,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(entry)
    return target
