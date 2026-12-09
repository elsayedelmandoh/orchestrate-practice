"""A tiny OpenAI-compatible server, for proving the loop runs without a real key.

It plays a fixed script: the first request gets a tool call, and once the tool
result is in the conversation it gets a final answer. Nothing leaves the machine.

    python scripts/mock_model_server.py --port 8765

    OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 \
    OPENAI_MODEL=mock python src/main.py "What is 21 * 2?"

Pass `--plan plan.json` to script a longer run: a list of turns, each either a
list of tool calls or a final answer. `{tool_1}` in a final answer is replaced by
the output of the first tool call, `{tool_2}` by the second, and so on.

    python scripts/mock_model_server.py --port 8765 --plan scripts/mock_plan.example.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EXPRESSION = "21 * 2"
TOOL_REFERENCE = re.compile(r"\{tool_(\d+)\}")


def _render(template: str, messages: list[dict]) -> str:
    """Replace {tool_N} with the Nth tool output in the conversation."""
    outputs = [str(message.get("content", "")) for message in messages if message.get("role") == "tool"]

    def replace(match: re.Match) -> str:
        index = int(match.group(1))
        return outputs[index - 1] if 0 < index <= len(outputs) else ""

    return TOOL_REFERENCE.sub(replace, template)


def _plan_reply(plan: list[dict], messages: list[dict]) -> dict:
    step = sum(1 for message in messages if message.get("role") == "assistant")
    if step >= len(plan):
        return {"role": "assistant", "content": "mock plan finished"}
    turn = plan[step]
    if not turn.get("tool_calls"):
        return {"role": "assistant", "content": _render(str(turn.get("final", "")), messages)}
    calls = [
        {
            "id": f"call_{step}_{index}",
            "type": "function",
            "function": {
                "name": spec["name"],
                "arguments": json.dumps(spec.get("arguments") or {}),
            },
        }
        for index, spec in enumerate(turn["tool_calls"])
    ]
    return {"role": "assistant", "content": str(turn.get("content", "")), "tool_calls": calls}


def build_reply(messages: list[dict], plan: list[dict] | None = None) -> dict:
    if plan:
        return _plan_reply(plan, messages)

    tool_messages = [message for message in messages if message.get("role") == "tool"]
    if not tool_messages:
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "calculate",
                        "arguments": json.dumps({"expression": EXPRESSION}),
                    },
                }
            ],
        }
    result = str(tool_messages[-1].get("content", "")).strip()
    return {
        "role": "assistant",
        "content": f"The tool computed {EXPRESSION} = {result}.",
    }


class MockHandler(BaseHTTPRequestHandler):
    plan: list[dict] | None = None

    def _send_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 (http.server naming)
        """Answer the models endpoint, so scripts/list_models.py can be tried offline."""
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(
                {
                    "object": "list",
                    "data": [
                        {"id": "mock", "object": "model"},
                        {"id": "mock-echo", "object": "model"},
                    ],
                }
            )
            return
        self.send_error(404, "not found")

    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self.send_error(400, "body is not JSON")
            return

        reply = build_reply(body.get("messages") or [], self.plan)
        payload = {
            "id": "mock-completion",
            "object": "chat.completion",
            "model": body.get("model", "mock"),
            "choices": [
                {
                    "index": 0,
                    "message": reply,
                    "finish_reason": "tool_calls" if reply.get("tool_calls") else "stop",
                }
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        self._send_json(payload)

    def log_message(self, fmt: str, *args) -> None:
        print("mock: " + (fmt % args), file=sys.stderr)


def _handler_class(plan: list[dict] | None):
    return type("PlannedMockHandler", (MockHandler,), {"plan": plan})


def serve(port: int = 8765, plan: list[dict] | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler_class(plan))
    print(f"mock model listening on http://127.0.0.1:{server.server_address[1]}/v1", file=sys.stderr)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock OpenAI-compatible model server.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--plan", help="JSON file with the turns to play.")
    args = parser.parse_args()

    plan = None
    if args.plan:
        with open(args.plan, encoding="utf-8") as handle:
            plan = json.load(handle)

    server = serve(args.port, plan)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
