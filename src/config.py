"""Run configuration, read from environment variables (see .env.example).

One provider is used per run: OpenAI if OPENAI_API_KEY is set, otherwise Gemini
through its OpenAI-compatible endpoint. Both can be pointed at any compatible
server (a local model, a proxy, the mock server in scripts/) with the *_BASE_URL
variables.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

OPENAI_BASE_URL_DEFAULT = "https://api.openai.com/v1"
OPENAI_MODEL_DEFAULT = "gpt-4o-mini"
GEMINI_BASE_URL_DEFAULT = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_MODEL_DEFAULT = "gemini-3.5-flash-lite"

# Limits are defaults, not the point of the exercise: a challenge that needs more
# steps or a longer budget raises them through the environment.
MAX_STEPS_DEFAULT = 12
REQUEST_TIMEOUT_DEFAULT = 60.0
TIME_BUDGET_DEFAULT = 900.0
MAX_TOOL_ERRORS_DEFAULT = 3


class ConfigError(RuntimeError):
    """The run cannot start: a key is missing or a setting is not a number."""


@dataclass(frozen=True)
class Config:
    provider: str
    api_key: str
    base_url: str
    model: str
    max_steps: int = MAX_STEPS_DEFAULT
    request_timeout: float = REQUEST_TIMEOUT_DEFAULT
    time_budget: float = TIME_BUDGET_DEFAULT
    max_consecutive_tool_errors: int = MAX_TOOL_ERRORS_DEFAULT


def _positive(env: Mapping[str, str], name: str, default, cast=float):
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be greater than 0, got {raw!r}")
    return value


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Build the run config, or raise ConfigError with a message worth reading."""
    env = os.environ if env is None else env

    openai_key = env.get("OPENAI_API_KEY", "").strip()
    gemini_key = env.get("GEMINI_API_KEY", "").strip()

    if openai_key:
        provider = "openai"
        api_key = openai_key
        base_url = env.get("OPENAI_BASE_URL", "").strip() or OPENAI_BASE_URL_DEFAULT
        model = env.get("OPENAI_MODEL", "").strip() or OPENAI_MODEL_DEFAULT
    elif gemini_key:
        provider = "gemini"
        api_key = gemini_key
        base_url = env.get("GEMINI_BASE_URL", "").strip() or GEMINI_BASE_URL_DEFAULT
        model = env.get("GEMINI_MODEL", "").strip() or GEMINI_MODEL_DEFAULT
    else:
        raise ConfigError(
            "No API key found. Copy .env.example to .env and set OPENAI_API_KEY "
            "or GEMINI_API_KEY."
        )

    return Config(
        provider=provider,
        api_key=api_key,
        base_url=base_url.rstrip("/"),
        model=model,
        max_steps=_positive(env, "AGENT_MAX_STEPS", MAX_STEPS_DEFAULT, int),
        request_timeout=_positive(env, "AGENT_REQUEST_TIMEOUT", REQUEST_TIMEOUT_DEFAULT),
        time_budget=_positive(env, "AGENT_TIME_BUDGET", TIME_BUDGET_DEFAULT),
        max_consecutive_tool_errors=_positive(
            env, "AGENT_MAX_TOOL_ERRORS", MAX_TOOL_ERRORS_DEFAULT, int
        ),
    )
