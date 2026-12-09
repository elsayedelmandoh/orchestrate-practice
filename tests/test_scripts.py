"""Log writing and packaging checks: the two things that decide if a submission is valid."""
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import log_turn  # noqa: E402
import package  # noqa: E402
from _redact import contains_secret, env_secrets, redact  # noqa: E402

GOOGLE_KEY = "AIza" + "b" * 35
OPENAI_KEY = "sk-" + "c" * 32


def test_redact_removes_known_values():
    text = f"the key is {GOOGLE_KEY} and that is all"

    cleaned = redact(text, [GOOGLE_KEY])

    assert GOOGLE_KEY not in cleaned
    assert "[REDACTED]" in cleaned


def test_redact_catches_keys_that_were_never_in_env():
    for text in (
        f"export OPENAI_API_KEY={OPENAI_KEY}",
        "Authorization: " + "Bearer " + "abcdef0123456789abcdef",
        "token ghp_" + "d" * 36,
    ):
        assert "abcdef0123456789" not in redact(text)
        assert OPENAI_KEY not in redact(text)


def test_redact_leaves_ordinary_text_alone():
    text = "Edited src/agent.py and ran 47 tests in 11.7s."
    assert redact(text, []) == text


def test_env_secrets_skips_comments_and_short_values(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# a comment\nGEMINI_API_KEY=" + GOOGLE_KEY + "\nSHORT=abc\nEMPTY=\n",
        encoding="utf-8",
    )

    assert env_secrets(env) == [GOOGLE_KEY]


def test_contains_secret_reports_without_revealing(tmp_path):
    assert contains_secret(b"value " + GOOGLE_KEY.encode(), [GOOGLE_KEY]) == "a configured secret"
    assert contains_secret(b"nothing here", [GOOGLE_KEY]) is None
    assert contains_secret(OPENAI_KEY.encode(), []) == "text shaped like an API key"


def test_log_entry_has_the_tool_line_and_no_key():
    entry = log_turn.build_entry(
        tool="Codex CLI",
        prompt=f"use {GOOGLE_KEY} please",
        summary="Ran the loop.",
        actions=["edited src/main.py"],
        secrets=[GOOGLE_KEY],
        branch="feat/x",
        now=datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc),
    )

    assert "tool=Codex CLI" in entry
    assert "branch=feat/x" in entry
    assert GOOGLE_KEY not in entry
    assert "[REDACTED]" in entry
    assert entry.startswith("## [2026-12-10T09:00:00+00:00]")


def test_session_start_entry_has_no_prompt_section():
    entry = log_turn.build_entry(tool="opencode", session_start=True, branch="main")

    assert "SESSION START" in entry
    assert "User Prompt" not in entry
    assert "tool=opencode" in entry


def test_log_turn_appends_and_never_rewrites(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_TRANSCRIPT", "1")
    log = tmp_path / "log.txt"

    log_turn.main(["--tool", "Codex CLI", "--prompt", "first", "--log", str(log)])
    log_turn.main(["--tool", "Codex CLI", "--prompt", "second", "--log", str(log)])

    text = log.read_text()
    assert text.count("## [") == 2
    assert "first" in text and "second" in text
    assert text.index("first") < text.index("second")


def _tree(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return tmp_path


def test_collect_skips_dataset_venv_and_secrets(tmp_path):
    _tree(
        tmp_path,
        {
            "README.md": "# readme",
            "src/main.py": "print('hi')",
            "dataset/requests.csv": "a,b\n1,2\n",
            ".env": "GEMINI_API_KEY=" + GOOGLE_KEY,
            "log.txt": "transcript",
            "__pycache__/x.pyc": "binary",
            ".venv/lib/thing.py": "x",
        },
    )

    names = {path.relative_to(tmp_path).as_posix() for path in package.collect(tmp_path)}

    assert names == {"README.md", "src/main.py"}


def test_package_builds_a_clean_zip(tmp_path):
    root = _tree(tmp_path / "repo", {"README.md": "# readme", "src/main.py": "print('hi')"})
    out = tmp_path / "dist" / "code.zip"

    code, problems = package.build(root, out)

    assert code == 0
    assert problems == []
    with zipfile.ZipFile(out) as archive:
        assert sorted(archive.namelist()) == ["README.md", "src/main.py"]


def test_package_refuses_a_missing_readme(tmp_path):
    root = _tree(tmp_path / "repo", {"src/main.py": "print('hi')"})

    code, problems = package.build(root, tmp_path / "code.zip")

    assert code == 1
    assert any("README.md" in problem for problem in problems)


def test_package_refuses_a_nested_archive(tmp_path):
    root = _tree(
        tmp_path / "repo",
        {"README.md": "# readme", "src/main.py": "print('hi')", "notes.zip": "PK"},
    )

    code, problems = package.build(root, tmp_path / "code.zip")

    assert code == 1
    assert any("nested archives" in problem for problem in problems)


def test_package_finds_a_key_copied_into_a_source_file(tmp_path):
    root = _tree(
        tmp_path / "repo",
        {
            "README.md": "# readme",
            "src/main.py": f'KEY = "{GOOGLE_KEY}"\n',
            ".env": "GEMINI_API_KEY=" + GOOGLE_KEY + "\n",
        },
    )

    code, problems = package.build(root, tmp_path / "code.zip")

    assert code == 1
    assert any("src/main.py" in problem for problem in problems)


def test_package_does_not_treat_a_large_file_as_a_violation(tmp_path):
    root = _tree(tmp_path / "repo", {"README.md": "# readme"})
    (root / "badge.gif").write_bytes(b"G" * (6 * 1024 * 1024))

    code, problems = package.build(root, tmp_path / "code.zip")

    assert code == 0
    assert problems == []
