from __future__ import annotations

from onyx.ui import BaseUI, PlainUI, make_ui


def test_plain_banner_and_boot(capsys):
    ui = PlainUI()
    ui.banner()
    ui.boot()
    out = capsys.readouterr().out
    assert "created by NeoZ" in out
    assert "shell ready" in out


def test_base_ui_boot_is_noop():
    BaseUI().boot()  # must not raise


def test_make_ui_quiet_is_silent():
    ui = make_ui(quiet=True)
    assert ui.quiet
    ui.banner()
    ui.boot()


def test_plain_ui_tool_cards(capsys):
    ui = PlainUI()
    ui.tool_call("read_file", {"path": "a.py"})
    ui.tool_result("read_file", "contents", ok=True)
    out = capsys.readouterr().out
    assert "read_file" in out
