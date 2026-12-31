from __future__ import annotations

from onyx.compact import (
    build_summary_prompt,
    compact,
    estimate_tokens,
    should_compact,
)
from onyx.messages import assistant, system, tool_result, user
from onyx.messages import ToolCall


def _convo(n: int) -> list[dict]:
    msgs = [system("you are onyx")]
    for i in range(n):
        msgs.append(user(f"message {i} " + "x" * 50))
        msgs.append(assistant(f"reply {i} " + "y" * 50))
    return msgs


def test_estimate_and_should_compact():
    msgs = _convo(20)
    assert estimate_tokens(msgs) > 0
    assert should_compact(msgs, budget=100)
    assert not should_compact(msgs, budget=10_000_000)
    assert not should_compact(msgs, budget=0)


def test_compact_keeps_system_and_recent():
    msgs = _convo(20)
    out, did = compact(msgs, lambda m: "SUMMARY", budget=100, keep_recent=6)
    assert did
    assert out[0]["role"] == "system"            # original system kept
    assert out[1]["role"] == "system"            # summary note inserted
    assert "SUMMARY" in out[1]["content"]
    assert len(out) < len(msgs)
    # last 6 preserved verbatim
    assert out[-1] == msgs[-1]


def test_compact_noop_when_small():
    msgs = _convo(2)
    out, did = compact(msgs, lambda m: "S", budget=100, keep_recent=6)
    assert not did
    assert out == msgs


def test_compact_does_not_orphan_tool_result():
    msgs = [system("s"), user("hi")]
    for i in range(10):
        msgs.append(assistant("", [ToolCall(f"c{i}", "x", {})]))
        msgs.append(tool_result(ToolCall(f"c{i}", "x", {}), "out"))
    out, did = compact(msgs, lambda m: "S", budget=1, keep_recent=3)
    assert did
    # the kept tail must not begin with an orphan tool message
    tail_start = 2  # head system + summary
    assert out[tail_start]["role"] != "tool"


def test_summary_prompt_is_self_contained():
    prompt = build_summary_prompt(_convo(3))
    assert prompt[0]["role"] == "system"
    assert "summarise" in prompt[0]["content"].lower()
