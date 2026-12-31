from __future__ import annotations

from onyx.messages import (
    ToolCall,
    assistant,
    system,
    text_of,
    tool_calls_of,
    tool_result,
    user,
)


def test_tool_call_json_arguments_parsed():
    tc = ToolCall.from_dict({"id": "1", "name": "grep", "arguments": '{"pattern": "x"}'})
    assert tc.arguments == {"pattern": "x"}


def test_tool_call_bad_json_preserved_raw():
    tc = ToolCall.from_dict({"id": "1", "name": "grep", "arguments": "{not json"})
    assert "_raw" in tc.arguments


def test_assistant_with_tool_calls_roundtrips():
    msg = assistant("hi", [ToolCall("1", "read_file", {"path": "a"})])
    calls = tool_calls_of(msg)
    assert calls[0].name == "read_file"
    assert text_of(msg) == "hi"


def test_tool_result_shape():
    r = tool_result(ToolCall("1", "x", {}), "out", ok=False)
    assert r["role"] == "tool"
    assert r["tool_call_id"] == "1"
    assert r["ok"] is False


def test_text_of_handles_list_content():
    assert text_of({"role": "assistant", "content": [{"text": "a"}, {"text": "b"}]}) == "ab"


def test_constructors():
    assert system("s")["role"] == "system"
    assert user("u")["content"] == "u"
