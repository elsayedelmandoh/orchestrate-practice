"""The agent loop: call the model, run the tools it asks for, stop on an answer.

The loop is bounded three ways: a step limit, a wall-clock budget checked before
every model call, and a cap on consecutive tool errors. Each of those stops the
run with its own error type, so main.py can report which one happened.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from llm import Reply, assistant_message
from tools import Tool, run_tool, tool_specs

SYSTEM_PROMPT = """You are an autonomous agent working on a timed task.

- Read the task, work out what you need, and use the tools when they help.
- Do not repeat a call that already failed the same way; change the arguments or
  the approach, or work with what you have.
- When you have the answer, reply with plain text and no tool calls. That text is
  written to the output file, so it must be complete and self-contained.
"""


class Model(Protocol):
    def complete(self, messages: list[dict[str, Any]], tools: list[dict] | None = None) -> Reply: ...


class AgentError(RuntimeError):
    """A run that stopped before the model produced a final answer."""

    def __init__(self, message: str, transcript: list[dict] | None = None, steps: int = 0) -> None:
        super().__init__(message)
        self.transcript = transcript or []
        self.steps = steps


class StepLimitReached(AgentError):
    """The step limit ran out with no final answer."""


class TimeBudgetExceeded(AgentError):
    """The wall-clock budget ran out before the next model call."""


class ToolErrorLimitReached(AgentError):
    """Too many tool calls failed in a row."""


@dataclass
class AgentResult:
    text: str
    steps: int
    tool_calls: int
    duration_s: float
    transcript: list[dict] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


class Agent:
    def __init__(
        self,
        task: str,
        model: Model,
        tools: dict[str, Tool],
        max_steps: int = 12,
        time_budget: float = 900.0,
        max_consecutive_tool_errors: int = 3,
        clock=time.monotonic,
    ) -> None:
        if not task.strip():
            raise ValueError("task is empty")
        self.task = task
        self.model = model
        self.tools = tools
        self.max_steps = max_steps
        self.time_budget = time_budget
        self.max_consecutive_tool_errors = max_consecutive_tool_errors
        self._clock = clock
        # Filled as the run goes, so a failed run still leaves a usable trace.
        self.trace: list[dict] = []
        self.tool_calls = 0
        self.messages: list[dict] = []
        self.usage = {"model_calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def run(self) -> AgentResult:
        started = self._clock()
        self.messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self.task},
        ]
        specs = tool_specs(self.tools)
        consecutive_errors = 0

        for step in range(1, self.max_steps + 1):
            elapsed = self._clock() - started
            if elapsed >= self.time_budget:
                raise TimeBudgetExceeded(
                    f"time budget of {self.time_budget:.0f}s ran out after {step - 1} steps",
                    transcript=self.messages,
                    steps=step - 1,
                )

            logging.info("step %d: calling model", step)
            reply = self.model.complete(self.messages, specs)
            self.usage["model_calls"] += 1
            self.usage["prompt_tokens"] += int((reply.usage or {}).get("prompt_tokens", 0))
            self.usage["completion_tokens"] += int((reply.usage or {}).get("completion_tokens", 0))
            self.messages.append(assistant_message(reply))
            entry: dict[str, Any] = {"step": step, "content": reply.content, "tool_calls": []}

            if not reply.tool_calls:
                self.trace.append(entry)
                logging.info("step %d: final answer (%d characters)", step, len(reply.content))
                return AgentResult(
                    text=reply.content.strip(),
                    steps=step,
                    tool_calls=self.tool_calls,
                    duration_s=self._clock() - started,
                    transcript=self.messages,
                    usage=dict(self.usage),
                )

            for call in reply.tool_calls:
                output, ok = run_tool(self.tools, call.name, call.arguments)
                self.tool_calls += 1
                self.messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": output}
                )
                entry["tool_calls"].append(
                    {"name": call.name, "arguments": call.arguments, "ok": ok, "output": output}
                )
                logging.info("step %d: tool %s ok=%s", step, call.name, ok)
                consecutive_errors = 0 if ok else consecutive_errors + 1
                if consecutive_errors >= self.max_consecutive_tool_errors:
                    self.trace.append(entry)
                    raise ToolErrorLimitReached(
                        f"{consecutive_errors} tool calls in a row failed; "
                        f"last was {call.name}: {output[:200]}",
                        transcript=self.messages,
                        steps=step,
                    )

            self.trace.append(entry)

        raise StepLimitReached(
            f"hit the {self.max_steps}-step limit without a final answer",
            transcript=self.messages,
            steps=self.max_steps,
        )
