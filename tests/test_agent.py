"""Loop behaviour, with a scripted model instead of a real one."""
import pytest

from agent import Agent, StepLimitReached, TimeBudgetExceeded, ToolErrorLimitReached
from llm import Reply, ToolCall
from tools import make_tools


class FakeModel:
    """Returns the scripted replies in order and records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages, tools=None):
        self.calls.append([dict(message) for message in messages])
        if not self.replies:
            raise AssertionError("model was called more times than the script allows")
        return self.replies.pop(0)


def calculate_call(expression="2 + 2", call_id="call_1"):
    return ToolCall(id=call_id, name="calculate", arguments=f'{{"expression": "{expression}"}}')


def test_final_answer_without_tools(tmp_path):
    model = FakeModel([Reply(content="42")])
    result = Agent(task="what is the answer", model=model, tools=make_tools(tmp_path)).run()

    assert result.text == "42"
    assert result.steps == 1
    assert result.tool_calls == 0


def test_tool_call_runs_and_result_goes_back_to_the_model(tmp_path):
    model = FakeModel([Reply(content="", tool_calls=[calculate_call()]), Reply(content="it is 4")])
    result = Agent(task="add 2 and 2", model=model, tools=make_tools(tmp_path)).run()

    assert result.text == "it is 4"
    assert result.steps == 2
    assert result.tool_calls == 1
    tool_message = model.calls[1][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call_1"
    assert tool_message["content"] == "4"


def test_step_limit_stops_the_run_and_keeps_the_transcript(tmp_path):
    replies = [Reply(content="", tool_calls=[calculate_call(call_id=f"c{i}")]) for i in range(5)]
    agent = Agent(task="loop forever", model=FakeModel(replies), tools=make_tools(tmp_path), max_steps=2)

    with pytest.raises(StepLimitReached) as caught:
        agent.run()

    assert "2-step" in str(caught.value)
    assert caught.value.steps == 2
    assert caught.value.transcript
    assert agent.trace  # the trace survives a failed run


def test_tool_error_is_reported_to_the_model_and_the_run_continues(tmp_path):
    missing = ToolCall(id="c1", name="read_file", arguments='{"path": "nope.txt"}')
    model = FakeModel([Reply(content="", tool_calls=[missing]), Reply(content="file is not there")])

    result = Agent(task="read the file", model=model, tools=make_tools(tmp_path)).run()

    assert result.text == "file is not there"
    assert model.calls[1][-1]["content"].startswith("error:")


def test_consecutive_tool_errors_end_the_run(tmp_path):
    broken = ToolCall(id="c1", name="calculate", arguments='{"expression": "1/0"}')
    replies = [Reply(content="", tool_calls=[broken]) for _ in range(5)]
    agent = Agent(
        task="divide by zero",
        model=FakeModel(replies),
        tools=make_tools(tmp_path),
        max_consecutive_tool_errors=2,
    )

    with pytest.raises(ToolErrorLimitReached):
        agent.run()


def test_time_budget_is_checked_before_each_model_call(tmp_path):
    ticks = iter([0.0, 1.0, 20.0])
    agent = Agent(
        task="slow task",
        model=FakeModel([Reply(content="", tool_calls=[calculate_call()])]),
        tools=make_tools(tmp_path),
        time_budget=10.0,
        clock=lambda: next(ticks),
    )

    with pytest.raises(TimeBudgetExceeded):
        agent.run()


def test_empty_task_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        Agent(task="   ", model=FakeModel([]), tools=make_tools(tmp_path))
