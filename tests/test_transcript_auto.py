"""Runs record themselves in the transcript, and the dataset swap is one command."""
import csv
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

import batch
import main as main_module

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inspect_dataset  # noqa: E402

GOOGLE_KEY = "AIza" + "e" * 35


@pytest.fixture(autouse=True)
def transcript_on(monkeypatch):
    monkeypatch.setenv("AGENT_TRANSCRIPT", "1")


def _args(tmp_path, **over):
    base = {
        "tool": "Codex CLI",
        "transcript_path": str(tmp_path / "log.txt"),
        "no_transcript": False,
    }
    base.update(over)
    return Namespace(**base)


def test_log_run_writes_one_entry(tmp_path):
    main_module.log_run(
        _args(tmp_path),
        task="Summarise dataset/requests.csv",
        summary="Answered every row in 4 steps.",
        actions=["ran python src/main.py", "wrote output/result.txt"],
    )

    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert text.startswith("## [")
    assert "Summarise dataset/requests.csv" in text
    assert "Answered every row in 4 steps." in text
    assert "tool=Codex CLI" in text
    assert "branch=" in text


def test_log_run_appends_after_an_earlier_entry(tmp_path):
    for summary in ("first run", "second run"):
        main_module.log_run(_args(tmp_path), task="task", summary=summary, actions=[])

    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert text.count("## [") == 2
    assert text.index("first run") < text.index("second run")


def test_no_transcript_flag_writes_nothing(tmp_path):
    main_module.log_run(
        _args(tmp_path, no_transcript=True),
        task="task",
        summary="summary",
        actions=[],
    )

    assert not (tmp_path / "log.txt").exists()


def test_the_env_switch_stops_a_run_from_logging(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_TRANSCRIPT", "0")

    main_module.log_run(_args(tmp_path), task="task", summary="summary", actions=[])

    assert not (tmp_path / "log.txt").exists()


def test_log_run_redacts_a_key_in_the_summary(tmp_path):
    main_module.log_run(
        _args(tmp_path),
        task="task",
        summary=f"the key was {GOOGLE_KEY}",
        actions=[],
    )

    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert GOOGLE_KEY not in text
    assert "[REDACTED]" in text


@pytest.fixture()
def challenge_dir(tmp_path):
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "requests.csv").write_text(
        "request_id,question\nR1,first question\nR2,second question\n", encoding="utf-8"
    )
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "row.md").write_text("Row:\n{row}\nKeys:\n{schema}\n", encoding="utf-8")
    (tmp_path / "challenge.json").write_text(
        json.dumps(
            {
                "dataset_dir": "dataset",
                "input_file": "requests.csv",
                "id_column": "request_id",
                "output_columns": ["request_id", "decision", "reason"],
                "prompt_template": "prompts/row.md",
                "answer_schema": {"decision": "approve or reject"},
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_dry_run_prints_the_prompt_and_writes_no_output(challenge_dir, capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    code = batch.main(
        ["--challenge", str(challenge_dir / "challenge.json"), "--dry-run", "--limit", "1"]
    )

    printed = capsys.readouterr().out
    assert code == 0
    assert "no model call made" in printed
    assert "first question" in printed
    assert "second question" not in printed
    assert not (challenge_dir / "dataset" / "output.csv").exists()


def _write_dataset(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "requests.csv").write_text(
        "request_id,question\nR1,first\nR2,second\n", encoding="utf-8"
    )
    (folder / "profiles.csv").write_text(
        "user_id,plan\nU1,free\n", encoding="utf-8"
    )
    (folder / "output.csv").write_text(
        "request_id,decision,reason\n", encoding="utf-8"
    )


def test_inspect_dataset_drafts_the_challenge(tmp_path, capsys):
    dataset = tmp_path / "dataset"
    _write_dataset(dataset)

    code = inspect_dataset.main(
        ["--dataset", str(dataset), "--write", str(tmp_path / "challenge.json")]
    )

    printed = capsys.readouterr().out
    assert code == 0
    assert "requests.csv: 2 rows" in printed
    draft = json.loads((tmp_path / "challenge.json").read_text(encoding="utf-8"))
    assert draft["input_file"] == "requests.csv"
    assert draft["id_column"] == "request_id"
    assert draft["output_columns"] == ["request_id", "decision", "reason"]
    assert set(draft["answer_schema"]) == {"decision", "reason"}
    assert draft["prompt_template"] == "prompts/row.md"


def test_inspect_dataset_picks_the_id_column_it_is_given(tmp_path):
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "items.csv").write_text("ticket_ref,text\nA-1,hello\n", encoding="utf-8")

    result = inspect_dataset.scan(dataset)
    draft = inspect_dataset.draft(dataset, result)

    assert draft["id_column"] == "ticket_ref"
    assert draft["output_columns"][0] == "ticket_ref"
    assert draft["input_file"] == "items.csv"


def test_inspect_dataset_handles_a_missing_folder(tmp_path, capsys):
    code = inspect_dataset.main(["--dataset", str(tmp_path / "nope")])

    assert code == 2
    assert "is not a folder" in capsys.readouterr().err
