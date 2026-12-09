"""Chat-completions client for any OpenAI-compatible endpoint.

OpenAI, Gemini's OpenAI-compatible endpoint and local servers all speak the same
request/response shape, so one client covers them. The only provider-specific
parts are the base URL, the key and the model name, which come from config.py.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import requests

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
ERROR_EXCERPT_CHARS = 400


class ModelError(RuntimeError):
    """The model call failed in a way retrying did not fix."""


@dataclass
class ToolCall:
    """One tool call the model asked for."""

    id: str
    name: str
    arguments: str  # raw JSON string exactly as the model sent it
    # Some providers attach data to a call that has to come back with it.
    # Gemini puts a thought signature here; dropping it makes the next request 400.
    extra_content: dict | None = None


@dataclass
class Reply:
    """What the model said in one turn: text, tool calls, or both."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


def assistant_message(reply: Reply) -> dict[str, Any]:
    """Turn a Reply back into the message shape the API expects in history."""
    message: dict[str, Any] = {"role": "assistant", "content": reply.content or ""}
    if reply.tool_calls:
        calls = []
        for call in reply.tool_calls:
            echoed = {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            if call.extra_content is not None:
                echoed["extra_content"] = call.extra_content
            calls.append(echoed)
        message["tool_calls"] = calls
    return message


def _excerpt(text: str) -> str:
    text = " ".join((text or "").split())
    if len(text) > ERROR_EXCERPT_CHARS:
        return text[:ERROR_EXCERPT_CHARS] + "..."
    return text


def _parse(response: requests.Response) -> Reply:
    try:
        data = response.json()
    except ValueError as exc:
        raise ModelError("model endpoint returned a body that is not JSON") from exc

    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelError(f"unexpected response shape: {_excerpt(json.dumps(data))}") from exc

    calls: list[ToolCall] = []
    for index, raw in enumerate(message.get("tool_calls") or []):
        function = raw.get("function") or {}
        arguments = function.get("arguments")
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments if arguments is not None else {})
        extra = raw.get("extra_content")
        calls.append(
            ToolCall(
                id=str(raw.get("id") or f"call_{index}"),
                name=str(function.get("name") or ""),
                arguments=arguments,
                extra_content=extra if isinstance(extra, dict) else None,
            )
        )

    content = message.get("content") or ""
    if not isinstance(content, str):
        content = json.dumps(content)

    usage = data.get("usage") or {}
    return Reply(
        content=content,
        tool_calls=calls,
        usage={
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        },
    )


def _retry_after(response: requests.Response) -> float | None:
    """The delay a provider asked for, when it says so."""
    raw = (response.headers or {}).get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(str(raw).strip()))
    except ValueError:
        return None


class ChatModel:
    """Small wrapper around POST {base_url}/chat/completions with retries."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 60.0,
        max_retries: int = 2,
        max_rate_limit_retries: int = 4,
        backoff: float = 2.0,
        max_backoff: float = 60.0,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = api_key
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_rate_limit_retries = max_rate_limit_retries
        self.backoff = backoff
        self.max_backoff = max_backoff
        self._session = session or requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def complete(self, messages: list[dict[str, Any]], tools: list[dict] | None = None) -> Reply:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        attempt = 0
        while True:
            attempt += 1
            try:
                response = self._session.post(
                    self.url, json=payload, headers=self._headers(), timeout=self.timeout
                )
            except requests.RequestException as exc:
                if attempt > self.max_retries:
                    raise ModelError(f"request to {self.url} failed: {exc}") from exc
                self._wait(attempt, f"network error ({exc})")
                continue

            if response.status_code in RETRY_STATUS:
                # A free tier runs into 429s constantly, so rate limits get more
                # attempts than a broken server does.
                allowed = (
                    self.max_rate_limit_retries
                    if response.status_code == 429
                    else self.max_retries
                )
                if attempt <= allowed:
                    self._wait(attempt, f"HTTP {response.status_code}", _retry_after(response))
                    continue

            if response.status_code >= 400:
                raise ModelError(
                    f"model request failed with HTTP {response.status_code}: "
                    f"{_excerpt(response.text)}"
                )

            return _parse(response)

    def _wait(self, attempt: int, reason: str, retry_after: float | None = None) -> None:
        delay = retry_after if retry_after is not None else self.backoff * attempt
        delay = min(delay, self.max_backoff)
        logging.warning("model call retry %d in %.1fs: %s", attempt, delay, reason)
        time.sleep(delay)
