import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(autouse=True)
def no_transcript(monkeypatch):
    """Keep test runs out of log.txt, the file that gets uploaded as the transcript."""
    monkeypatch.setenv("AGENT_TRANSCRIPT", "0")


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    """Keep tests off the developer's .env, which can hold a real key.

    Without this, a test that expects "no key" would read .env and make a real
    request instead of checking the error path.
    """
    import main as main_module

    monkeypatch.setattr(main_module, "load_dotenv", lambda *args, **kwargs: False, raising=False)
