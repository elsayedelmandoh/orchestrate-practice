"""Print the models your key can call, so a run does not stall on a model name.

    python scripts/list_models.py

Reads the same .env as the agent, asks the provider which models are available,
and prints them. Model names change (Gemini 2.0 Flash is already shut down), so
check here instead of trusting a name from a tutorial.
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import ConfigError, load_config  # noqa: E402

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def list_models(provider: str, api_key: str, base_url: str, timeout: float = 30.0):
    """Return [(model_id, display_name)] for models that can answer a prompt."""
    if provider == "gemini":
        url = GEMINI_MODELS_URL
        headers = {"x-goog-api-key": api_key}
    else:
        url = base_url.rstrip("/") + "/models"
        headers = {"Authorization": f"Bearer {api_key}"}

    response = requests.get(url, headers=headers, timeout=timeout)
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}: {' '.join(response.text.split())[:300]}")

    payload = response.json()
    found = []
    for item in payload.get("models") or payload.get("data") or []:
        name = str(item.get("name") or item.get("id") or "").rsplit("/", 1)[-1]
        methods = item.get("supportedGenerationMethods") or []
        if methods and "generateContent" not in methods:
            continue
        found.append((name, str(item.get("displayName") or "")))
    return found


def main() -> int:
    load_dotenv(ROOT / ".env")
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"{config.provider}: asking which models this key can call")
    try:
        models = list_models(config.provider, config.api_key, config.base_url)
    except (RuntimeError, requests.RequestException, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not models:
        print("no models came back; the key may be restricted")
        return 1
    for name, display in models:
        print(f"  {name}" + (f"  ({display})" if display else ""))
    print(f"\ncurrent GEMINI_MODEL / OPENAI_MODEL setting: {config.model}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
