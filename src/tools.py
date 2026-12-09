"""Tools the agent can call.

Each tool returns text for the model. Anything that goes wrong is raised as
ToolError and handed back to the model as an `error: ...` message, so one bad
call does not end the run. Filesystem tools are confined to a working directory.
"""
from __future__ import annotations

import ast
import csv
import io
import json
import logging
import operator
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

MAX_FILE_BYTES = 200_000
MAX_OUTPUT_CHARS = 4_000
MAX_LIST_ENTRIES = 200
MAX_CSV_SCAN_ROWS = 200_000
HTTP_TIMEOUT_S = 20


class ToolError(RuntimeError):
    """A tool could not do what the model asked for."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable[..., str]

    def spec(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {"abs": abs, "round": round, "min": min, "max": max, "sum": sum}


def _eval_node(node: ast.AST):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ToolError("calculate only handles numbers")
        return node.value
    if isinstance(node, ast.BinOp):
        op = _BIN_OPS.get(type(node.op))
        if op is None:
            raise ToolError(f"operator {type(node.op).__name__} is not allowed")
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 10**6):
            raise ToolError("exponent is too large")
        return op(left, right)
    if isinstance(node, ast.UnaryOp):
        op = _UNARY_OPS.get(type(node.op))
        if op is None:
            raise ToolError(f"operator {type(node.op).__name__} is not allowed")
        return op(_eval_node(node.operand))
    if isinstance(node, ast.Call):
        name = getattr(node.func, "id", None)
        function = _FUNCTIONS.get(name) if name else None
        if function is None:
            raise ToolError(f"function {name!r} is not allowed")
        return function(*[_eval_node(arg) for arg in node.args])
    raise ToolError(f"{type(node).__name__} is not allowed in calculate")


def _safe_path(root: Path, path: str) -> Path:
    candidate = Path(path)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ToolError(f"path {path!r} is outside the working directory {root}") from exc
    return resolved


def make_tools(root: Path) -> dict[str, Tool]:
    """Build the tool set for one run, rooted at `root` for file access."""
    root = Path(root).resolve()

    def read_file(path: str) -> str:
        target = _safe_path(root, path)
        if not target.is_file():
            raise ToolError(f"{path!r} is not a file")
        size = target.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ToolError(f"{path!r} is {size} bytes, over the {MAX_FILE_BYTES}-byte limit")
        return target.read_text(encoding="utf-8", errors="replace")

    def write_file(path: str, content: str) -> str:
        target = _safe_path(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} characters to {path}"

    def list_files(path: str = ".") -> str:
        target = _safe_path(root, path)
        if not target.is_dir():
            raise ToolError(f"{path!r} is not a directory")
        entries = sorted(target.iterdir(), key=lambda item: item.name)
        lines = [
            f"{item.name}/" if item.is_dir() else item.name
            for item in entries[:MAX_LIST_ENTRIES]
        ]
        if len(entries) > MAX_LIST_ENTRIES:
            lines.append(f"... {len(entries) - MAX_LIST_ENTRIES} more entries")
        return "\n".join(lines) or "(empty directory)"

    def http_get(url: str, max_chars: int = 2_000) -> str:
        if not url.lower().startswith(("http://", "https://")):
            raise ToolError("http_get only accepts http:// and https:// URLs")
        try:
            response = requests.get(
                url,
                timeout=HTTP_TIMEOUT_S,
                headers={"User-Agent": "orchestrate-agent/1.0"},
            )
        except requests.RequestException as exc:
            raise ToolError(f"request to {url} failed: {exc}") from exc
        body = response.text[: max(200, min(max_chars, MAX_OUTPUT_CHARS))]
        return f"HTTP {response.status_code} from {url}\n{body}"

    def csv_query(path: str, column: str = "", value: str = "", limit: int = 20) -> str:
        """Filter a CSV by one column, or sample it when no column is given."""
        target = _safe_path(root, path)
        if not target.is_file():
            raise ToolError(f"{path!r} is not a file")
        try:
            limit = max(1, min(int(limit), 100))
        except (TypeError, ValueError):
            raise ToolError("limit must be a whole number")

        matches: list[dict] = []
        scanned = 0
        total = 0
        with target.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle)
            fields = list(reader.fieldnames or [])
            if column and column not in fields:
                raise ToolError(
                    f"{path!r} has no column {column!r}. Columns: {', '.join(fields[:40])}"
                )
            needle = str(value).lower()
            for row in reader:
                scanned += 1
                if scanned > MAX_CSV_SCAN_ROWS:
                    break
                if column and needle not in str(row.get(column, "")).lower():
                    continue
                total += 1
                if len(matches) < limit:
                    matches.append(row)

        header = f"{scanned} rows scanned, {total} matching"
        if scanned >= MAX_CSV_SCAN_ROWS:
            header += f" (stopped at {MAX_CSV_SCAN_ROWS} rows)"
        if not matches:
            return header + "\n(no matching rows)"

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(matches)
        return header + f", showing {len(matches)}\n" + buffer.getvalue()

    def calculate(expression: str) -> str:
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ToolError(f"{expression!r} is not a valid expression") from exc
        value = _eval_node(tree)
        return f"{value:g}" if isinstance(value, float) else str(value)

    tools = [
        Tool(
            name="read_file",
            description="Read a UTF-8 text file from the working directory.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path, relative to the working directory."}
                },
                "required": ["path"],
            },
            func=read_file,
        ),
        Tool(
            name="write_file",
            description="Write a UTF-8 text file in the working directory, creating folders as needed.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path, relative to the working directory."},
                    "content": {"type": "string", "description": "Full text to write."},
                },
                "required": ["path", "content"],
            },
            func=write_file,
        ),
        Tool(
            name="list_files",
            description="List the entries in a directory of the working directory.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path, relative to the working directory. Defaults to '.'."}
                },
                "required": [],
            },
            func=list_files,
        ),
        Tool(
            name="csv_query",
            description=(
                "Search a CSV file in the dataset by one column value, or sample it. "
                "Returns the matching rows as CSV plus how many rows were scanned."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "CSV path, relative to the working directory."},
                    "column": {"type": "string", "description": "Column to filter on. Leave empty to sample rows."},
                    "value": {"type": "string", "description": "Case-insensitive substring to look for in that column."},
                    "limit": {"type": "integer", "description": "Maximum rows to return (default 20, max 100)."},
                },
                "required": ["path"],
            },
            func=csv_query,
        ),
        Tool(
            name="http_get",
            description="Fetch a URL over HTTP(S) and return the status and the start of the body.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "http:// or https:// URL."},
                    "max_chars": {"type": "integer", "description": "How much of the body to return (default 2000)."},
                },
                "required": ["url"],
            },
            func=http_get,
        ),
        Tool(
            name="calculate",
            description="Evaluate an arithmetic expression. Numbers, + - * / // % **, and abs/round/min/max/sum only.",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "Expression such as (21 * 2) + 8."}
                },
                "required": ["expression"],
            },
            func=calculate,
        ),
    ]
    return {tool.name: tool for tool in tools}


def tool_specs(tools: dict[str, Tool]) -> list[dict]:
    """Schemas in a stable order, so the same run sends the same request."""
    return [tools[name].spec() for name in sorted(tools)]


def run_tool(tools: dict[str, Tool], name: str, arguments: str) -> tuple[str, bool]:
    """Run one tool call. Never raises: returns (text for the model, ok)."""
    tool = tools.get(name)
    if tool is None:
        available = ", ".join(sorted(tools)) or "none"
        return (f"error: unknown tool {name!r}. Available tools: {available}.", False)

    raw = (arguments or "").strip()
    try:
        kwargs = json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        return (f"error: arguments for {name} are not valid JSON ({exc.msg})", False)
    if not isinstance(kwargs, dict):
        return (f"error: arguments for {name} must be a JSON object", False)

    try:
        output = tool.func(**kwargs)
    except ToolError as exc:
        return (f"error: {exc}", False)
    except TypeError as exc:
        return (f"error: wrong arguments for {name}: {exc}", False)
    except Exception as exc:  # a tool crash is the model's problem to see, not the run's
        logging.exception("tool %s crashed", name)
        return (f"error: {name} crashed: {exc}", False)

    text = str(output)
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + f"\n... [truncated at {MAX_OUTPUT_CHARS} characters]"
    return (text, True)
