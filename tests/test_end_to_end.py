"""End to end: real HTTP against the mock model server, then a full main() run."""
import importlib.util
import json
import threading
from pathlib import Path

import pytest

import main as main_module
from agent import Agent
from llm import ChatModel
from tools import make_tools

ROOT = Path(__file__).resolve().parent.parent


def _load_mock_server():
    spec = importlib.util.spec_from_file_location(
        "mock_model_server", ROOT / "scripts" / "mock_model_server.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def mock_server():
    """Start mock servers on free ports; returns a function that gives the base URL."""
    module = _load_mock_server()
    servers = []

    def start(plan=None):
        server = module.serve(0, plan)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/v1"

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()


def test_loop_runs_against_the_mock_server(tmp_path, mock_server):
    model = ChatModel(api_key="mock", base_url=mock_server(), model="mock", timeout=10)
    result = Agent(task="What is 21 * 2?", model=model, tools=make_tools(tmp_path)).run()

    assert result.tool_calls == 1
    assert result.steps == 2
    assert "42" in result.text


def test_plan_script_drives_several_tools(tmp_path, mock_server):
    plan = [
        {"tool_calls": [{"name": "write_file", "arguments": {"path": "a.txt", "content": "hi"}}]},
        {"tool_calls": [{"name": "read_file", "arguments": {"path": "a.txt"}}]},
        {"final": "the file said {tool_2}"},
    ]
    model = ChatModel(api_key="mock", base_url=mock_server(plan), model="mock", timeout=10)
    result = Agent(task="write and read a file", model=model, tools=make_tools(tmp_path)).run()

    assert result.tool_calls == 2
    assert result.steps == 3
    assert result.text == "the file said hi"


def test_main_writes_result_and_run_json(tmp_path, mock_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "mock")
    monkeypatch.setenv("OPENAI_BASE_URL", mock_server())
    monkeypatch.setenv("OPENAI_MODEL", "mock")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out_dir = tmp_path / "output"

    code = main_module.main(
        [
            "--out-dir",
            str(out_dir),
            "--logs-dir",
            str(tmp_path / "logs"),
            "What is 21 * 2?",
        ]
    )

    assert code == main_module.EXIT_OK
    assert "42" in (out_dir / "result.txt").read_text()
    run = json.loads((out_dir / "run.json").read_text())
    assert run["status"] == "ok"
    assert run["steps"] == 2
    assert run["tool_calls"] == 1
    assert run["trace"][0]["tool_calls"][0]["name"] == "calculate"


def test_missing_key_exits_with_config_error(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    code = main_module.main(
        ["--out-dir", str(tmp_path / "output"), "--logs-dir", str(tmp_path / "logs"), "a task"]
    )

    assert code == main_module.EXIT_CONFIG
    assert not (tmp_path / "output" / "result.txt").exists()


def test_model_error_is_reported_in_run_json(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "mock")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")  # nothing listening
    monkeypatch.setenv("OPENAI_MODEL", "mock")
    monkeypatch.setenv("AGENT_REQUEST_TIMEOUT", "1")
    out_dir = tmp_path / "output"

    code = main_module.main(
        ["--out-dir", str(out_dir), "--logs-dir", str(tmp_path / "logs"), "a task"]
    )

    assert code == main_module.EXIT_MODEL
    run = json.loads((out_dir / "run.json").read_text())
    assert run["status"] == "failed"
    assert "failed" in run["error"]


def test_list_models_works_against_the_mock(mock_server):
    spec = importlib.util.spec_from_file_location("list_models", ROOT / "scripts" / "list_models.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    found = module.list_models("openai", "mock", mock_server(), timeout=10)

    assert [name for name, _ in found] == ["mock", "mock-echo"]
