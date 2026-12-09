"""Append one turn to log.txt, the transcript the submission is scored on.

The Orchestrate starter repos ship an AGENTS.md that tells every coding tool to
log its turns to `log.txt` in the repo root; that file is uploaded as the chat
transcript. This does the writing, with redaction, so a key cannot end up in it.

    python scripts/log_turn.py --session-start --tool "Codex CLI"
    python scripts/log_turn.py --tool "Codex CLI" --prompt "add batch mode" \
        --summary "Added src/batch.py and tests." --action "edited src/batch.py"

The tool name must be the exact harness name; the grader checks it.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _redact import env_secrets, redact  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "log.txt"
TITLE_LIMIT = 80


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Append one turn to log.txt.")
    parser.add_argument("--tool", required=True, help="Exact harness name, e.g. 'Codex CLI'.")
    parser.add_argument("--prompt", default="", help="The user's message for this turn.")
    parser.add_argument("--summary", default="", help="What you did, two to five sentences.")
    parser.add_argument("--action", action="append", default=[], help="Repeatable: a file, command or tool.")
    parser.add_argument("--session-start", action="store_true", help="Write the session-start entry.")
    parser.add_argument("--log", default=str(LOG_PATH))
    args = parser.parse_args(argv)

    if not args.tool.strip():
        print("error: --tool is required and cannot be blank", file=sys.stderr)
        return 2

    entry = build_entry(
        tool=args.tool.strip(),
        prompt=args.prompt,
        summary=args.summary,
        actions=args.action,
        session_start=args.session_start,
        secrets=env_secrets(ROOT / ".env"),
    )
    path = Path(args.log)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(entry)
    print(f"appended to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
