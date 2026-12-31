from __future__ import annotations

import json

from onyx.messages import ToolCall, assistant, system, tool_result, user
from onyx.providers import (
    AnthropicProvider,
    OfflineProvider,
    OpenAIProvider,
    TextDelta,
    ToolCallEvent,
    UsageEvent,
)


def collect(stream):
    text, calls, usage = [], [], UsageEvent()
    for ev in stream:
        if isinstance(ev, TextDelta):
            text.append(ev.text)
        elif isinstance(ev, ToolCallEvent):
            calls.append(ev.call)
        elif isinstance(ev, UsageEvent):
            usage = ev
    return "".join(text), calls, usage


def test_offline_default_reply():
    p = OfflineProvider()
    text, calls, _ = collect(p.stream([user("hello")]))
    assert "offline" in text.lower()
    assert calls == []


def test_offline_script_emits_tool_call():
    script = [{"text": "doing it", "tool_calls": [ToolCall("1", "list_dir", {"path": "."})]}]
    p = OfflineProvider(script=script)
    text, calls, usage = collect(p.stream([user("go")]))
    assert text == "doing it"
    assert calls and calls[0].name == "list_dir"


def test_openai_message_translation_roundtrip():
    msgs = [
        system("sys"),
        user("hi"),
        assistant("calling", [ToolCall("call_1", "grep", {"pattern": "x"})]),
        tool_result(ToolCall("call_1", "grep", {}), "match", ok=True),
    ]
    out = OpenAIProvider._to_openai_messages(msgs)
    assert out[0]["role"] == "system"
    assistant_msg = next(m for m in out if m["role"] == "assistant")
    assert assistant_msg["tool_calls"][0]["function"]["name"] == "grep"
    # arguments are JSON-encoded strings in the OpenAI dialect
    assert json.loads(assistant_msg["tool_calls"][0]["function"]["arguments"]) == {"pattern": "x"}
    tool_msg = next(m for m in out if m["role"] == "tool")
    assert tool_msg["tool_call_id"] == "call_1"


def test_anthropic_split_system_and_tools():
    msgs = [
        system("you are onyx"),
        user("hi"),
        assistant("", [ToolCall("tu_1", "read_file", {"path": "a"})]),
        tool_result(ToolCall("tu_1", "read_file", {}), "data", ok=True),
    ]
    sys_text, conv = AnthropicProvider._split(msgs)
    assert sys_text == "you are onyx"
    # tool result is modelled as a user turn with a tool_result block
    last = conv[-1]
    assert last["role"] == "user"
    assert last["content"][0]["type"] == "tool_result"
    assert last["content"][0]["tool_use_id"] == "tu_1"
