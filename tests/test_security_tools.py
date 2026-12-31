from __future__ import annotations

from onyx.approval import ApprovalPolicy
from onyx.security.report import render_markdown, summarise
from onyx.security.scan import Finding, scan_code, scan_secrets
from onyx.security.scope import Scope
from onyx.security.tools import build_security_tools
from onyx.tools import ToolContext
from onyx.ui import BaseUI


def ctx_for(workspace):
    return ToolContext(workspace=workspace, approval=ApprovalPolicy(mode="auto"), ui=BaseUI())


def test_static_tools_only_without_scope():
    tools = build_security_tools(Scope())
    names = {t.name for t in tools}
    assert "sec_code_review" in names
    assert "sec_secret_scan" in names
    assert "sec_report" in names
    # no network tools without an authorised scope
    assert "sec_http_headers" not in names
    assert "sec_port_check" not in names


def test_network_tools_appear_with_scope():
    tools = build_security_tools(Scope(in_scope=["example.com"]))
    names = {t.name for t in tools}
    assert {"sec_http_headers", "sec_tls_info", "sec_dns", "sec_port_check"} <= names


def test_code_review_tool_runs(tmp_path):
    (tmp_path / "x.py").write_text("eval(data)\n", encoding="utf-8")
    tool = {t.name: t for t in build_security_tools(Scope())}["sec_code_review"]
    out = tool.run({"path": "."}, ctx_for(tmp_path))
    assert "py-eval-exec" in out


def test_report_tool_writes_markdown(tmp_path):
    (tmp_path / "x.py").write_text("os.system(cmd)\n", encoding="utf-8")
    tool = {t.name: t for t in build_security_tools(Scope())}["sec_report"]
    out = tool.run({"path": ".", "output": "report.md"}, ctx_for(tmp_path))
    assert "report.md" in out
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "Onyx Security Report" in report
    assert "NeoZ" in report


def test_network_tool_refuses_out_of_scope(tmp_path):
    from onyx.tools import ToolError

    tool = {t.name: t for t in build_security_tools(Scope(in_scope=["example.com"]))}["sec_dns"]
    try:
        tool.run({"host": "unauthorised.test"}, ctx_for(tmp_path))
    except ToolError as exc:
        assert "scope" in str(exc).lower()
    else:  # pragma: no cover
        raise AssertionError("expected ToolError for out-of-scope host")


def test_report_rendering_counts():
    findings = [
        Finding("a", "high", "f.py", 1, "m"),
        Finding("b", "low", "g.py", 2, "m"),
    ]
    counts = summarise(findings)
    assert counts["high"] == 1 and counts["low"] == 1
    md = render_markdown(findings, scope_text="example.com")
    assert "Summary" in md and "example.com" in md
