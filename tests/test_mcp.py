from __future__ import annotations

import sys
from pathlib import Path

import pytest

from onyx.mcp import MCPManager, MCPServer

SERVER = str(Path(__file__).parent / "fixtures" / "mcp_echo_server.py")


@pytest.fixture
def server():
    s = MCPServer(name="echo", command=sys.executable, args=["-I", SERVER])
    s.start(timeout=30)
    yield s
    s.stop()


def test_lists_tools(server):
    names = [t["name"] for t in server.tools]
    assert "echo" in names


def test_calls_tool(server):
    out = server.call("echo", {"text": "onyx"})
    assert out == "echo: onyx"


def test_manager_wraps_tools_with_prefix():
    mgr = MCPManager()
    tools = mgr.start_all({"echo": {"command": sys.executable, "args": ["-I", SERVER]}})
    try:
        names = [t.name for t in tools]
        assert "echo.echo" in names
        tool = next(t for t in tools if t.name == "echo.echo")
        assert tool.run({"text": "hi"}, None) == "echo: hi"
    finally:
        mgr.stop_all()


def test_missing_command_is_reported():
    mgr = MCPManager()
    tools = mgr.start_all({"broken": {"command": "definitely-not-a-real-binary-xyz"}})
    assert tools == []
