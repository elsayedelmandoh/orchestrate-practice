"""Entry point: read the task, run the agent loop, write the output files.

    python src/main.py                    # task from input/task.txt
    python src/main.py "the task text"    # task on the command line
    python src/main.py --task-file t.txt  # task from a file
    cat t.txt | python src/main.py --task-file -   # task from stdin

Writes output/result.txt (the answer) and output/run.json (how the run went).
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from agent import Agent, AgentError, StepLimitReached, TimeBudgetExceeded, ToolErrorLimitReached
from config import Config, ConfigError, load_config
from llm import ChatModel, ModelError
from tools import make_tools

ROOT = Path(__file__).resolve().parent.parent
SEED = 42

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_STEP_LIMIT = 3
EXIT_TIME_BUDGET = 4
EXIT_TOOL_ERRORS = 5
EXIT_MODEL = 6
EXIT_TASK = 7

EXIT_BY_ERROR = {
    StepLimitReached: EXIT_STEP_LIMIT,
    TimeBudgetExceeded: EXIT_TIME_BUDGET,
    ToolErrorLimitReached: EXIT_TOOL_ERRORS,
    ModelError: EXIT_MODEL,
}

TRACE_TEXT_LIMIT = 4_000


class TaskError(RuntimeError):
    """No task was supplied, or the one supplied cannot be read."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Orchestrate agent on one task.")
    parser.add_argument("task", nargs="?", help="Task text, or a path to a file holding it.")
    parser.add_argument("--task-file", help="Read the task from this file ('-' for stdin).")
    parser.add_argument("--out-dir", default=str(ROOT / "output"), help="Where result.txt and run.json go.")
    parser.add_argument("--logs-dir", default=str(ROOT / "logs"), help="Where run.log goes.")
    parser.add_argument("--tool", default="orchestrate-practice", help="Name written to the transcript's tool= line.")
    parser.add_argument("--transcript-path", default=str(ROOT / "log.txt"), help="Transcript to append the run to.")
    parser.add_argument("--no-transcript", action="store_true", help="Do not write a transcript entry.")
    return parser


def read_task(args: argparse.Namespace) -> str:
    if args.task_file:
        if args.task_file == "-":
            text = sys.stdin.read().strip()
            if not text:
                raise TaskError("nothing arrived on stdin")
            return text
        path = Path(args.task_file)
        if not path.is_file():
            raise TaskError(f"task file {path} does not exist")
        return path.read_text(encoding="utf-8").strip()

    if args.task:
        candidate = Path(args.task)
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").strip()
        return args.task.strip()

    default = ROOT / "input" / "task.txt"
    if default.is_file():
        return default.read_text(encoding="utf-8").strip()

    raise TaskError(
        "no task given. Pass one: python src/main.py 'the task', --task-file path, "
        "or put it in input/task.txt (see input/task.example.txt)."
    )


def _trim(value, limit: int = TRACE_TEXT_LIMIT):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"... [truncated at {limit} characters]"
    if isinstance(value, list):
        return [_trim(item, limit) for item in value]
    if isinstance(value, dict):
        return {key: _trim(item, limit) for key, item in value.items()}
    return value


def write_outputs(
    out_dir: Path,
    *,
    text: str,
    status: str,
    error: str | None,
    exit_code: int,
    config: Config | None,
    task: str,
    steps: int,
    tool_calls: int,
    duration_s: float,
    trace: list[dict],
    started_at: str,
    usage: dict | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.txt").write_text(text, encoding="utf-8")
    run = {
        "status": status,
        "error": error,
        "exit_code": exit_code,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": config.provider if config else None,
        "model": config.model if config else None,
        "steps": steps,
        "tool_calls": tool_calls,
        "duration_s": round(duration_s, 2),
        "usage": usage or {},
        "task": task,
        "trace": _trim(trace),
    }
    (out_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    load_dotenv(ROOT / ".env")
    random.seed(SEED)

    out_dir = Path(args.out_dir)
    logs_dir = Path(args.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=logs_dir / "run.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    try:
        task = read_task(args)
    except TaskError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_TASK

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        logging.error("config: %s", exc)
        return EXIT_CONFIG

    logging.info("task: %s", task)
    model = ChatModel(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        timeout=config.request_timeout,
    )
    agent = Agent(
        task=task,
        model=model,
        tools=make_tools(ROOT),
        max_steps=config.max_steps,
        time_budget=config.time_budget,
        max_consecutive_tool_errors=config.max_consecutive_tool_errors,
    )

    print(f"running {config.provider}:{config.model}, max {config.max_steps} steps")
    started = time.monotonic()
    try:
        result = agent.run()
    except (AgentError, ModelError) as exc:
        code = EXIT_BY_ERROR.get(type(exc), EXIT_MODEL)
        transcript = getattr(exc, "transcript", [])
        write_outputs(
            out_dir,
            text=_last_assistant_text(transcript),
            status="failed",
            error=str(exc),
            exit_code=code,
            config=config,
            task=task,
            steps=getattr(exc, "steps", 0),
            tool_calls=agent.tool_calls,
            duration_s=time.monotonic() - started,
            trace=agent.trace,
            started_at=started_at,
            usage=agent.usage,
        )
        print(f"error: {exc}", file=sys.stderr)
        print(f"wrote {out_dir / 'run.json'} (status failed, exit {code})")
        log_run(
            args,
            task=task,
            summary=f"The run failed with exit {code}: {exc}. No answer was written.",
            actions=["ran python src/main.py", f"wrote {out_dir / 'run.json'}"],
        )
        return code

    write_outputs(
        out_dir,
        text=result.text,
        status="ok",
        error=None,
        exit_code=EXIT_OK,
        config=config,
        task=task,
        steps=result.steps,
        tool_calls=result.tool_calls,
        duration_s=result.duration_s,
        trace=agent.trace,
        started_at=started_at,
        usage=result.usage,
    )
    print(
        f"done -> {out_dir / 'result.txt'} "
        f"({result.steps} steps, {result.tool_calls} tool calls, {result.duration_s:.1f}s)"
    )
    log_run(
        args,
        task=task,
        summary=(
            f"Ran the agent loop on one task: {result.steps} steps, {result.tool_calls} tool calls, "
            f"{result.usage.get('prompt_tokens', 0)} input and {result.usage.get('completion_tokens', 0)} "
            f"output tokens in {result.duration_s:.1f}s."
        ),
        actions=["ran python src/main.py", f"wrote {out_dir / 'result.txt'}"],
    )
    return EXIT_OK


def log_run(args: argparse.Namespace, *, task: str, summary: str, actions: list[str]) -> None:
    """Append this run to the scored transcript, unless it was switched off."""
    if getattr(args, "no_transcript", False):
        return
    try:
        from transcript import append_entry

        append_entry(
            tool=args.tool,
            prompt=task,
            summary=summary,
            actions=actions,
            path=args.transcript_path,
        )
    except OSError as exc:
        print(f"warning: could not write the transcript entry: {exc}", file=sys.stderr)


def _last_assistant_text(transcript: list[dict]) -> str:
    for message in reversed(transcript):
        if message.get("role") == "assistant" and message.get("content"):
            return str(message["content"]).strip()
    return ""


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
