"""Client behaviour against scripted HTTP responses, no network."""
import json

from llm import ChatModel, Reply, ToolCall, assistant_message


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.sent = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.sent.append({"url": url, "json": json, "headers": headers})
        return FakeResponse(self.payload, self.status_code)


def completion(message):
    return {"choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}]}


def test_gemini_tool_call_keeps_its_thought_signature():
    signature = {"google": {"thought_signature": "sig-abc"}}
    session = FakeSession(
        completion(
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                        "extra_content": signature,
                    }
                ],
            }
        )
    )
    model = ChatModel(api_key="k", base_url="http://x/v1", model="m", session=session)

    reply = model.complete([{"role": "user", "content": "read a.txt"}])

    assert reply.tool_calls[0].extra_content == signature
    echoed = assistant_message(reply)
    assert echoed["tool_calls"][0]["extra_content"] == signature
    assert echoed["tool_calls"][0]["function"]["arguments"] == '{"path": "a.txt"}'


def test_openai_tool_call_carries_no_extra_fields():
    session = FakeSession(
        completion(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "calculate", "arguments": '{"expression": "1+1"}'},
                    }
                ],
            }
        )
    )
    model = ChatModel(api_key="k", base_url="http://x/v1", model="m", session=session)

    reply = model.complete([{"role": "user", "content": "add"}])

    echoed = assistant_message(reply)
    assert "extra_content" not in echoed["tool_calls"][0]
    assert echoed["content"] == ""


def test_request_is_deterministic_and_carries_the_key():
    session = FakeSession(completion({"role": "assistant", "content": "done"}))
    model = ChatModel(api_key="secret-key", base_url="http://x/v1/", model="m", session=session)
    tools = [{"type": "function", "function": {"name": "t", "description": "", "parameters": {}}}]

    model.complete([{"role": "user", "content": "hi"}], tools)

    sent = session.sent[0]
    assert sent["url"] == "http://x/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer secret-key"
    assert sent["json"]["temperature"] == 0
    assert sent["json"]["tool_choice"] == "auto"
    assert sent["json"]["tools"] == tools


def test_error_status_becomes_a_model_error():
    import pytest

    from llm import ModelError

    session = FakeSession({"error": {"message": "bad model"}}, status_code=404)
    model = ChatModel(api_key="k", base_url="http://x/v1", model="m", session=session, max_retries=0)

    with pytest.raises(ModelError) as caught:
        model.complete([{"role": "user", "content": "hi"}])

    assert "404" in str(caught.value)
    assert "bad model" in str(caught.value)


def test_reply_defaults_are_empty():
    reply = Reply()
    assert reply.content == ""
    assert reply.tool_calls == []
    assert ToolCall(id="1", name="n", arguments="{}").extra_content is None
