"""A tiny OpenAI-compatible server so the pipeline can be proven without a key.

It answers every chat completion with a syntactically valid plan built from the
prompt text: it reads the budget and the eligible scopes out of the rendered prompt,
funds the first eligible placement, and leaves the rest unallocated. The numbers are
not a real answer, they only exercise the writer, the validator and the evaluator.

    python code/mock_model.py --port 8765
    OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_MODEL=mock \
        python code/main.py --limit 2 --out /tmp/mock-output.csv
"""
from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def build_answer(prompt: str) -> dict:
    budget = 100.0
    match = re.search(r"budget_usd: ([0-9.]+)", prompt)
    if match:
        budget = float(match.group(1))
    case_id = "unknown"
    match = re.search(r"case_id: (\S+)", prompt)
    if match:
        case_id = match.group(1)
    scopes = re.findall(r"- (scope_\d+) \|[^\n]*eligible=1", prompt)
    ads = re.findall(r"- (ad_\d+) \| campaign", prompt)
    allocation = []
    if scopes and ads:
        allocation = [
            {
                "ad_variant_id": ads[0],
                "scope": {"scope_id": scopes[0]},
                "allocation_usd": round(min(budget, 50), 2),
            }
        ]
    spent = sum(a["allocation_usd"] for a in allocation)
    return {
        "allocations_json": allocation,
        "unallocated_budget_usd": round(budget - spent, 2),
        "decision_metrics_json": [],
        "creative_recommendations_json": [],
        "comparisons_json": [],
        "evidence_refs_json": [{"source_id": case_id, "detail": "mock run"}],
        "rationale": "Mock answer for pipeline testing only.",
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        prompt = "\n".join(
            message.get("content", "") for message in body.get("messages", [])
        )
        answer = build_answer(prompt)
        payload = {
            "id": "mock-1",
            "object": "chat.completion",
            "model": body.get("model", "mock"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": json.dumps(answer)},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": max(1, len(prompt) // 4), "completion_tokens": 120},
        }
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # keep the console quiet
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(f"mock model on http://127.0.0.1:{args.port}/v1", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
