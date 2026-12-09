"""A tiny OpenAI-compatible server, for proving the loop runs without a real key.

It plays a fixed script: the first request gets a tool call, and once the tool
result is in the conversation it gets a final answer. Nothing leaves the machine.

    python scripts/mock_model_server.py --port 8765

    OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 \
    OPENAI_MODEL=mock python src/main.py "What is 21 * 2?"
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EXPRESSION = "21 * 2"


def build_reply(messages: list[dict]) -> dict:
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
    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self.send_error(400, "body is not JSON")
            return

        reply = build_reply(body.get("messages") or [])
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
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:
        print("mock: " + (fmt % args), file=sys.stderr)


def serve(port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), MockHandler)
    print(f"mock model listening on http://127.0.0.1:{server.server_address[1]}/v1", file=sys.stderr)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock OpenAI-compatible model server.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = serve(args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
