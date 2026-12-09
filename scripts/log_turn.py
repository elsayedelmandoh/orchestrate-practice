"""Append one turn to log.txt, the transcript the submission is scored on.

The Orchestrate starter repos ship an AGENTS.md that tells every coding tool to
log its turns to `log.txt` in the repo root; that file is uploaded as the chat
transcript. This is the command-line way to write one entry; the runners write
their own entries through `src/transcript.py`.

    python scripts/log_turn.py --session-start --tool "Codex CLI"
    python scripts/log_turn.py --tool "Codex CLI" --prompt "add batch mode" \
        --summary "Added src/batch.py and tests." --action "edited src/batch.py"

The tool name must be the exact harness name; the grader checks it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript import DEFAULT_LOG, append_entry, build_entry, git_branch  # noqa: E402,F401

LOG_PATH = DEFAULT_LOG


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

    path = append_entry(
        tool=args.tool.strip(),
        prompt=args.prompt,
        summary=args.summary,
        actions=args.action,
        path=args.log,
        session_start=args.session_start,
    )
    print(f"appended to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
