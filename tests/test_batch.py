"""Batch mode: rows in, submission CSV out, usage report written."""
import csv
import importlib.util
import json
import threading
from pathlib import Path

import pytest

import batch

ROOT = Path(__file__).resolve().parent.parent
ANSWER = '{"decision": "approve", "reason": "fits the budget"}'


def _load_mock_server():
    spec = importlib.util.spec_from_file_location(
        "mock_model_server", ROOT / "scripts" / "mock_model_server.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def mock_server():
    module = _load_mock_server()
    servers = []

    def start(plan=None):
        server = module.serve(0, plan)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/v1"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def challenge_dir(tmp_path):
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "requests.csv").write_text(
        "request_id,question\nR1,first question\nR2,second question\nR3,third question\n",
        encoding="utf-8",
    )
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "row.md").write_text("Row:\n{row}\nKeys:\n{schema}\n", encoding="utf-8")
    config = {
        "dataset_dir": "dataset",
        "input_file": "requests.csv",
        "id_column": "request_id",
        "output_columns": ["request_id", "decision", "reason"],
        "prompt_template": "prompts/row.md",
        "answer_schema": {"decision": "approve or reject", "reason": "one sentence"},
        "usage_report": "code/evaluation/usage_report.md",
    }
    (tmp_path / "challenge.json").write_text(json.dumps(config), encoding="utf-8")
    return tmp_path


def _run(challenge_dir, mock_server, plan, *extra):
    import os

    os.environ["OPENAI_API_KEY"] = "mock"
    os.environ["OPENAI_BASE_URL"] = mock_server(plan)
    os.environ["OPENAI_MODEL"] = "mock"
    os.environ.pop("GEMINI_API_KEY", None)
    return batch.main(
        [
            "--challenge",
            str(challenge_dir / "challenge.json"),
            "--out",
            str(challenge_dir / "dataset" / "output.csv"),
            "--logs-dir",
            str(challenge_dir / "logs"),
            *extra,
        ]
    )


def test_writes_one_row_per_input_row_in_order(challenge_dir, mock_server):
    code = _run(challenge_dir, mock_server, [{"final": ANSWER}])

    assert code == batch.EXIT_OK
    with (challenge_dir / "dataset" / "output.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["request_id"] for row in rows] == ["R1", "R2", "R3"]
    assert all(row["decision"] == "approve" for row in rows)
    assert all(row["reason"] == "fits the budget" for row in rows)
    assert list(rows[0]) == ["request_id", "decision", "reason"]


def test_writes_the_usage_report_the_submission_needs(challenge_dir, mock_server):
    _run(challenge_dir, mock_server, [{"final": ANSWER}])

    report = (challenge_dir / "code" / "evaluation" / "usage_report.md").read_text()
    assert "Rows written: 3" in report
    assert "openai:mock" in report
    assert "no price configured" in report


def test_row_without_json_is_written_empty_and_reported(challenge_dir, mock_server):
    code = _run(challenge_dir, mock_server, [{"final": "I cannot answer that."}])

    assert code == batch.EXIT_ROWS_FAILED
    with (challenge_dir / "dataset" / "output.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["request_id"] for row in rows] == ["R1", "R2", "R3"]
    assert rows[0]["decision"] == ""
    assert "Rows written: 3 (0 complete, 3 incomplete)" in (
        challenge_dir / "code" / "evaluation" / "usage_report.md"
    ).read_text()


def test_limit_only_runs_that_many_rows(challenge_dir, mock_server):
    _run(challenge_dir, mock_server, [{"final": ANSWER}], "--limit", "2")

    with (challenge_dir / "dataset" / "output.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["request_id"] for row in rows] == ["R1", "R2"]


def test_second_run_skips_finished_rows(challenge_dir, mock_server):
    _run(challenge_dir, mock_server, [{"final": ANSWER}])
    _run(challenge_dir, mock_server, [{"final": ANSWER}])

    report = (challenge_dir / "code" / "evaluation" / "usage_report.md").read_text()
    assert "Rows written: 0" in report


def test_parse_answer_pulls_json_out_of_prose():
    cells, complete = batch.parse_answer(
        'Sure. Here it is:\n{"decision": "reject", "reason": "no cash left"}\nThanks.',
        ["request_id", "decision", "reason"],
        "request_id",
    )
    assert complete is True
    assert cells == {"decision": "reject", "reason": "no cash left"}


def test_parse_answer_marks_missing_columns_incomplete():
    cells, complete = batch.parse_answer('{"decision": "reject"}', ["request_id", "decision", "reason"], "request_id")
    assert complete is False
    assert cells["reason"] == ""


def test_parse_answer_keeps_lists_as_json():
    cells, _ = batch.parse_answer(
        '{"decision": "reject", "reason": ["a", "b"]}', ["request_id", "decision", "reason"], "request_id"
    )
    assert cells["reason"] == '["a", "b"]'


def test_prompt_gets_the_row_and_the_schema(challenge_dir):
    challenge = batch.Challenge.load(challenge_dir / "challenge.json")
    template = challenge.prompt_template.read_text()

    prompt = batch.render_prompt(template, {"request_id": "R9", "question": "why?"}, challenge.answer_schema)

    assert "- request_id: R9" in prompt
    assert "- question: why?" in prompt
    assert "- decision: approve or reject" in prompt


def _allow_only(challenge_dir, allowed):
    path = challenge_dir / "challenge.json"
    config = json.loads(path.read_text())
    config["answer_schema"] = {
        "decision": {"meaning": "the call", "allowed": allowed},
        "reason": "one sentence",
    }
    path.write_text(json.dumps(config), encoding="utf-8")


def test_allowed_values_are_shown_in_the_prompt(challenge_dir, mock_server):
    _allow_only(challenge_dir, ["approve", "reject"])
    challenge = batch.Challenge.load(challenge_dir / "challenge.json")

    prompt = batch.render_prompt(
        challenge.prompt_template.read_text(), {"request_id": "R1"}, challenge.answer_schema
    )

    assert "the call (one of: approve, reject)" in prompt


def test_value_outside_the_allowed_set_is_counted(challenge_dir, mock_server):
    _allow_only(challenge_dir, ["approve", "reject"])
    code = _run(challenge_dir, mock_server, [{"final": '{"decision": "maybe", "reason": "unsure"}'}])

    assert code == batch.EXIT_ROWS_FAILED
    report = (challenge_dir / "code" / "evaluation" / "usage_report.md").read_text()
    assert "Rows with a value outside the allowed set: 3" in report


def test_value_inside_the_allowed_set_stays_complete(challenge_dir, mock_server):
    _allow_only(challenge_dir, ["approve", "reject"])
    code = _run(challenge_dir, mock_server, [{"final": ANSWER}])

    assert code == batch.EXIT_OK
    report = (challenge_dir / "code" / "evaluation" / "usage_report.md").read_text()
    assert "Rows with a value outside the allowed set: 0" in report
