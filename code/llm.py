"""One model client, two wire formats.

Gemini's native generateContent endpoint is the default because it is what a free
AI Studio key gives you, and it can be asked for JSON directly. An OpenAI-compatible
base URL is supported too, which is how the run is tested end to end without a key
(scripts/mock_server.py in this folder).

Nothing here retries forever: 429 and 5xx get a few backed-off attempts, then the
row fails and the runner moves on with an empty cell and a logged reason.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = os.environ.get("GEMINI_MODEL") or os.environ.get("OPENAI_MODEL") or "gemini-3.5-flash-lite"
MAX_ATTEMPTS = 4


class ModelError(RuntimeError):
    """The provider refused or failed the call after the retries."""


@dataclass
class Reply:
    text: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    provider: str = ""
    attempts: int = 1
    raw: dict = field(default_factory=dict)


def _post(url: str, payload: dict, headers: dict, timeout: int) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class Model:
    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: int = 120,
        temperature: float = 0.2,
    ):
        self.model = model or DEFAULT_MODEL
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "").rstrip("/")
        self.timeout = timeout
        self.temperature = temperature
        if not self.api_key:
            raise ModelError("no API key: set GEMINI_API_KEY (or OPENAI_API_KEY with OPENAI_BASE_URL)")
        self.provider = "openai-compatible" if self.base_url else "gemini"

    def _gemini(self, system: str, prompt: str) -> Reply:
        url = f"{GEMINI_BASE}/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
                "maxOutputTokens": 16384,
            },
        }
        data = _post(url, payload, {"Content-Type": "application/json"}, self.timeout)
        candidates = data.get("candidates") or []
        if not candidates:
            raise ModelError(f"no candidates: {json.dumps(data)[:400]}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata", {})
        return Reply(
            text=text,
            prompt_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0),
            model=self.model,
            provider=self.provider,
            raw=data,
        )

    def _openai(self, system: str, prompt: str) -> Reply:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        data = _post(
            url,
            payload,
            {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            self.timeout,
        )
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content", "")
        usage = data.get("usage", {})
        return Reply(
            text=text,
            prompt_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            model=self.model,
            provider=self.provider,
            raw=data,
        )


    def _gemini_parts(self, system: str, prompt: str, images: list[tuple[bytes, str]]) -> Reply:
        """Same endpoint, with inline image parts for the creative pass."""
        import base64

        url = f"{GEMINI_BASE}/models/{self.model}:generateContent?key={self.api_key}"
        parts = [{"text": prompt}]
        for data, mime in images:
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}})
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
                "maxOutputTokens": 1024,
            },
        }
        data = _post(url, payload, {"Content-Type": "application/json"}, self.timeout)
        candidates = data.get("candidates") or []
        if not candidates:
            raise ModelError(f"no candidates: {json.dumps(data)[:300]}")
        text = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []))
        usage = data.get("usageMetadata", {})
        return Reply(
            text=text,
            prompt_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0),
            model=self.model,
            provider=self.provider,
        )

    def describe_images(self, system: str, prompt: str, images: list[tuple[bytes, str]]) -> Reply:
        last: Exception | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                reply = self._gemini_parts(system, prompt, images)
                reply.attempts = attempt
                return reply
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8")[:300]
                except Exception:  # noqa: BLE001
                    pass
                last = ModelError(f"HTTP {exc.code}: {detail}")
                if exc.code in (429, 500, 502, 503, 504):
                    time.sleep(min(60, (2 ** (attempt - 1)) * 5) + random.random())
                    continue
                raise last from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last = ModelError(f"{type(exc).__name__}: {exc}")
                time.sleep(min(30, 2 ** attempt))
        raise last or ModelError("image call failed")

    def complete(self, system: str, prompt: str) -> Reply:
        last: Exception | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                reply = self._gemini(system, prompt) if self.provider == "gemini" else self._openai(system, prompt)
                reply.attempts = attempt
                return reply
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8")[:400]
                except Exception:  # noqa: BLE001 - the body is best effort
                    pass
                last = ModelError(f"HTTP {exc.code}: {detail}")
                if exc.code in (429, 500, 502, 503, 504):
                    wait = min(60, (2 ** (attempt - 1)) * 5) + random.random()
                    time.sleep(wait)
                    continue
                raise last from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last = ModelError(f"{type(exc).__name__}: {exc}")
                time.sleep(min(30, 2 ** attempt))
        raise last or ModelError("model call failed")
