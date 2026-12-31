from __future__ import annotations

from onyx.agent import Agent
from onyx.approval import ApprovalPolicy
from onyx.config import Config
from onyx.messages import ToolCall
from onyx.providers import OfflineProvider
from onyx.tools import ToolContext, builtin_tools
from onyx.ui import BaseUI


def make_agent(workspace, script):
    config = Config.load(overrides={"workspace": str(workspace), "mode": "auto", "max_iterations": 10})
    ctx = ToolContext(workspace=workspace, approval=ApprovalPolicy(mode="auto"), ui=BaseUI())
    provider = OfflineProvider(script=script)
    return Agent(provider=provider, tools=builtin_tools(), config=config, ui=BaseUI(), ctx=ctx)


def test_agent_runs_tool_then_finishes(workspace):
    script = [
        {"text": "I will create the file.",
         "tool_calls": [ToolCall("c1", "write_file", {"path": "made.txt", "content": "by onyx"})]},
        {"text": "", "tool_calls": [ToolCall("c2", "finish", {"summary": "Created made.txt."})]},
    ]
    agent = make_agent(workspace, script)
    result = agent.run_turn("make a file")
    assert result.stopped == "done"
    assert result.tool_calls == 2
    assert (workspace / "made.txt").read_text(encoding="utf-8") == "by onyx"
    assert "made.txt" in result.text


def test_agent_plain_text_answer_ends_turn(workspace):
    agent = make_agent(workspace, [{"text": "Here is the answer.", "tool_calls": []}])
    result = agent.run_turn("question?")
    assert result.stopped == "done"
    assert "answer" in result.text


def test_agent_reports_tool_error_but_keeps_going(workspace):
    script = [
        {"tool_calls": [ToolCall("c1", "read_file", {"path": "ghost.txt"})]},
        {"tool_calls": [ToolCall("c2", "finish", {"summary": "handled"})]},
    ]
    agent = make_agent(workspace, script)
    result = agent.run_turn("read a missing file")
    # a tool result with ok=False must be present
    tool_msgs = [m for m in agent.messages if m["role"] == "tool"]
    assert any(not m.get("ok", True) for m in tool_msgs)
    assert result.stopped == "done"


def test_agent_hits_iteration_limit(workspace):
    # A provider that always asks for another command never finishes.
    script = [{"tool_calls": [ToolCall("c", "list_dir", {"path": "."})]}]
    agent = make_agent(workspace, script)
    agent.config.max_iterations = 3
    result = agent.run_turn("loop forever")
    assert result.stopped == "max_iterations"
    assert result.iterations == 3


def test_usage_is_tracked(workspace):
    agent = make_agent(workspace, [{"text": "hi", "tool_calls": []}])
    agent.run_turn("hello")
    assert agent.usage.requests >= 1
