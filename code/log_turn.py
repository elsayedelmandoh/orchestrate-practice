"""Append one development-transcript entry to log.txt in the challenge's format.

    python code/log_turn.py --session-start --tool OpenCode --model gemini-3.5-flash-lite
    python code/log_turn.py --title "check the run" --prompt "..." --summary "..." \
        --action "ran code/validate.py: 500 rows, all checks passed"

The format follows the December starter repo's AGENTS.md: a SESSION START block, then
one block per turn with User Prompt, Agent Response Summary, Actions and Context.
Secrets are never written: any value of a GEMINI/GOOGLE key in the environment is
replaced with [REDACTED].
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "log.txt"
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
]


def redact(text: str) -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY", "OPENAI_API_KEY"):
        value = os.environ.get(name)
        if value and len(value) > 8:
            text = text.replace(value, "[REDACTED]")
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def branch() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=ROOT, capture_output=True, text=True, timeout=10,
        ).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Append one entry to log.txt.")
    parser.add_argument("--tool", default="OpenCode")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--session-start", action="store_true")
    parser.add_argument("--title", default="")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--action", action="append", default=[])
    args = parser.parse_args(argv)

    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    lines = []
    if args.session_start:
        lines += [
            f"## [{stamp}] SESSION START",
            "",
            f"tool={args.tool}",
            f"model={args.model}",
            f"Repo Root: {ROOT}",
            f"Branch: {branch()}",
            "Worktree: main",
            "",
        ]
    else:
        lines += [
            f"## [{stamp}] {args.title or 'work'}",
            "",
            "User Prompt:",
            redact(args.prompt) or "(none recorded)",
            "",
            "Agent Response Summary:",
            redact(args.summary) or "(none recorded)",
            "",
            "Actions:",
        ]
        for action in args.action or ["none recorded"]:
            lines.append(f"- {redact(action)}")
        lines += [
            "",
            "Context:",
            f"tool={args.tool}",
            f"model={args.model}",
            f"branch={branch()}",
            "worktree=main",
            "",
        ]
    with LOG.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"appended to {LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
