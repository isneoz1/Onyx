from __future__ import annotations

import pytest

from onyx.approval import ApprovalPolicy
from onyx.tools import ToolContext, ToolError, builtin_tools
from onyx.ui import BaseUI


def run(tools, name, args, ctx):
    return tools.get(name).run(args, ctx)


def test_read_file_numbers_lines(tools, auto_ctx):
    out = run(tools, "read_file", {"path": "hello.txt"}, auto_ctx)
    assert "hello world" in out
    assert "1\t" in out or "     1" in out


def test_read_missing_file_errors(tools, auto_ctx):
    with pytest.raises(ToolError):
        run(tools, "read_file", {"path": "nope.txt"}, auto_ctx)


def test_write_then_read_roundtrip(tools, auto_ctx):
    run(tools, "write_file", {"path": "new/a.txt", "content": "payload"}, auto_ctx)
    out = run(tools, "read_file", {"path": "new/a.txt"}, auto_ctx)
    assert "payload" in out


def test_edit_requires_unique_match(tools, auto_ctx):
    run(tools, "write_file", {"path": "e.txt", "content": "x\nx\n"}, auto_ctx)
    with pytest.raises(ToolError):
        run(tools, "edit_file", {"path": "e.txt", "old_text": "x", "new_text": "y"}, auto_ctx)
    out = run(tools, "edit_file", {"path": "e.txt", "old_text": "x", "new_text": "y", "replace_all": True}, auto_ctx)
    assert "2 replacement" in out


def test_glob_finds_python(tools, auto_ctx):
    out = run(tools, "glob", {"pattern": "**/*.py"}, auto_ctx)
    assert "mod.py" in out


def test_grep_matches(tools, auto_ctx):
    out = run(tools, "grep", {"pattern": "def add"}, auto_ctx)
    assert "mod.py" in out


def test_list_dir(tools, auto_ctx):
    out = run(tools, "list_dir", {"path": "."}, auto_ctx)
    assert "hello.txt" in out
    assert "pkg/" in out


def test_path_escape_is_refused(tools, auto_ctx):
    with pytest.raises(ToolError):
        run(tools, "read_file", {"path": "../../etc/passwd"}, auto_ctx)


def test_readonly_blocks_writes(workspace):
    ctx = ToolContext(workspace=workspace, approval=ApprovalPolicy(mode="readonly"), ui=BaseUI())
    tools = builtin_tools()
    with pytest.raises(ToolError):
        tools.get("write_file").run({"path": "x.txt", "content": "y"}, ctx)


def test_run_command_echo(tools, auto_ctx):
    out = run(tools, "run_command", {"command": "echo onyx-ok"}, auto_ctx)
    assert "onyx-ok" in out
    assert "exit 0" in out
