from __future__ import annotations

import io

import pytest

from onyx.cli import App, build_parser, main
from onyx.commands import dispatch
from onyx.config import Config
from onyx.ui import BaseUI, PlainUI


def make_app(workspace, **over):
    over.setdefault("workspace", str(workspace))
    over.setdefault("provider", "offline")
    over.setdefault("mode", "auto")
    config = Config.load(overrides=over)
    return App(config, BaseUI(), assume_yes=True)


def test_parser_basic():
    args = build_parser().parse_args(["-p", "hello", "--mode", "auto"])
    assert args.print_prompt == "hello"
    assert args.mode == "auto"


def test_run_once_offline_prints(workspace, capsys):
    rc = main(["-p", "hello there", "-w", str(workspace), "--provider", "offline"])
    captured = capsys.readouterr()
    assert rc == 0
    assert "offline" in captured.out.lower()


def test_provider_switch_command(workspace):
    app = make_app(workspace)
    dispatch(app, "/provider openai")
    assert app.config.provider == "openai"


def test_mode_switch_command(workspace):
    app = make_app(workspace)
    dispatch(app, "/mode readonly")
    assert app.config.mode == "readonly"
    assert app.approval.mode == "readonly"


def test_quit_command(workspace):
    app = make_app(workspace)
    assert dispatch(app, "/quit") == "quit"


def test_save_and_resume_cycle(workspace):
    app = make_app(workspace)
    app.agent.messages.append({"role": "user", "content": "remember me"})
    app.save_session(title="t1")
    sid = app.session.id

    app2 = make_app(workspace)
    session = app2.store.load(sid)
    assert session is not None
    app2.adopt_session(session)
    assert any(m.get("content") == "remember me" for m in app2.agent.messages)


def test_clear_resets_conversation(workspace):
    app = make_app(workspace)
    app.agent.messages.append({"role": "user", "content": "x"})
    dispatch(app, "/clear")
    # only the system message remains
    assert [m["role"] for m in app.agent.messages] == ["system"]


def test_unknown_command_is_graceful(workspace):
    app = make_app(workspace)
    assert dispatch(app, "/nope") == "continue"
