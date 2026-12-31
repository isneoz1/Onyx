"""Expose the security toolkit to the agent as Onyx tools.

Static-analysis tools (code review, secret scan, dependency audit, report) are
always available when security mode is on, because they only read local files.
Network reconnaissance tools are added **only** when a non-empty authorised
scope exists, and each one re-checks the scope on every call.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..tools import Tool, ToolContext, ToolError
from . import recon
from .report import render_markdown, summarise, write_report
from .scan import scan_code, scan_secrets
from .scope import Scope


def _fmt_findings(findings, kind: str) -> str:
    if not findings:
        return f"{kind}: no findings."
    counts = summarise(findings)
    head = f"{kind}: {len(findings)} finding(s) — " + ", ".join(
        f"{k}:{v}" for k, v in counts.items() if v
    )
    lines = [head]
    for f in findings[:60]:
        lines.append(f"  [{f.severity}] {f.rule} {f.path}:{f.line} — {f.message}")
    if len(findings) > 60:
        lines.append(f"  … and {len(findings) - 60} more (use sec_report to save all).")
    return "\n".join(lines)


def build_security_tools(scope: Scope) -> list[Tool]:
    tools: list[Tool] = []

    # -- static analysis (always safe) ------------------------------------
    def _code_review(args: dict, ctx: ToolContext) -> str:
        findings = scan_code(ctx.resolve(args.get("path", ".") or "."))
        return _fmt_findings(findings, "code review")

    def _secret_scan(args: dict, ctx: ToolContext) -> str:
        findings = scan_secrets(ctx.resolve(args.get("path", ".") or "."))
        return _fmt_findings(findings, "secret scan")

    def _dep_audit(args: dict, ctx: ToolContext) -> str:
        return _run_dep_audit(ctx.workspace, int(args.get("timeout", 120) or 120))

    def _report(args: dict, ctx: ToolContext) -> str:
        root = ctx.resolve(args.get("path", ".") or ".")
        findings = scan_code(root) + scan_secrets(root)
        findings.sort(key=lambda f: (-f.rank(), f.path, f.line))
        out = ctx.resolve(args.get("output", "onyx-security-report.md"))
        ok, reason = ctx.approval.allow_write(ctx.rel(out))
        if not ok:
            raise ToolError(f"write refused: {reason}")
        write_report(findings, out, scope_text=scope.render() if not scope.is_empty() else "")
        return f"Wrote {ctx.rel(out)} — {len(findings)} finding(s)."

    tools += [
        Tool("sec_code_review",
             "Statically scan the workspace for insecure code patterns (eval, shell=True, disabled TLS verification, weak hashes, SQL string-building, …). Read-only.",
             {"type": "object", "properties": {"path": {"type": "string"}}},
             _code_review),
        Tool("sec_secret_scan",
             "Scan the workspace for committed secrets (API keys, private keys, tokens). Read-only; matches are redacted in output.",
             {"type": "object", "properties": {"path": {"type": "string"}}},
             _secret_scan),
        Tool("sec_dep_audit",
             "Audit project dependencies for known vulnerabilities using pip-audit / npm audit when available, else list manifests. Read-only.",
             {"type": "object", "properties": {"timeout": {"type": "integer"}}},
             _dep_audit),
        Tool("sec_report",
             "Run code review + secret scan and write a Markdown security report to the workspace.",
             {"type": "object", "properties": {"path": {"type": "string"}, "output": {"type": "string"}}},
             _report, writes=True),
    ]

    # -- network recon (only when authorised) -----------------------------
    if not scope.is_empty():
        def _headers(args: dict, ctx: ToolContext) -> str:
            try:
                return recon.http_security_headers(scope, str(args.get("url", ""))).render()
            except recon.ScopeError as exc:
                raise ToolError(f"out of scope: {exc}")
            except ConnectionError as exc:
                raise ToolError(str(exc))

        def _tls(args: dict, ctx: ToolContext) -> str:
            try:
                return recon.tls_info(scope, str(args.get("host", "")), int(args.get("port", 443) or 443)).render()
            except recon.ScopeError as exc:
                raise ToolError(f"out of scope: {exc}")
            except ConnectionError as exc:
                raise ToolError(str(exc))

        def _dns(args: dict, ctx: ToolContext) -> str:
            try:
                info = recon.dns_lookup(scope, str(args.get("host", "")))
            except recon.ScopeError as exc:
                raise ToolError(f"out of scope: {exc}")
            except ConnectionError as exc:
                raise ToolError(str(exc))
            return f"{info['host']} → " + ", ".join(info["addresses"])

        def _ports(args: dict, ctx: ToolContext) -> str:
            ports = args.get("ports")
            ports = [int(p) for p in ports] if isinstance(ports, list) else None
            try:
                return recon.port_check(scope, str(args.get("host", "")), ports).render()
            except recon.ScopeError as exc:
                raise ToolError(f"out of scope: {exc}")
            except ValueError as exc:
                raise ToolError(str(exc))

        tools += [
            Tool("sec_http_headers",
                 "Fetch an in-scope URL once and report present/missing HTTP security headers.",
                 {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
                 _headers),
            Tool("sec_tls_info",
                 "Inspect the TLS certificate of an in-scope host (subject, issuer, validity, SANs, protocol).",
                 {"type": "object", "properties": {"host": {"type": "string"}, "port": {"type": "integer"}}, "required": ["host"]},
                 _tls),
            Tool("sec_dns",
                 "Resolve an in-scope hostname to its IP addresses.",
                 {"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]},
                 _dns),
            Tool("sec_port_check",
                 "Bounded TCP-connect reachability check on a small list of ports of a single in-scope host (no range scanning).",
                 {"type": "object", "properties": {"host": {"type": "string"}, "ports": {"type": "array", "items": {"type": "integer"}}}, "required": ["host"]},
                 _ports),
        ]
    return tools


def _run_dep_audit(workspace: Path, timeout: int) -> str:
    workspace = Path(workspace)
    out: list[str] = []
    if (workspace / "requirements.txt").is_file() or (workspace / "pyproject.toml").is_file():
        if shutil.which("pip-audit"):
            res = _run(["pip-audit", "--progress-spinner", "off"], workspace, timeout)
            out.append("# pip-audit\n" + res)
        else:
            out.append("# python: pip-audit not installed (pip install pip-audit for CVE data). Manifests found.")
    if (workspace / "package.json").is_file():
        if shutil.which("npm"):
            res = _run(["npm", "audit", "--json"], workspace, timeout)
            out.append("# npm audit\n" + _summarise_npm(res))
        else:
            out.append("# node: npm not installed. package.json found.")
    if not out:
        return "dependency audit: no recognised manifest (requirements.txt, pyproject.toml, package.json)."
    return "\n\n".join(out)


def _run(cmd: list[str], cwd: Path, timeout: int) -> str:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return f"(timed out after {timeout}s)"
    except Exception as exc:  # pragma: no cover
        return f"(failed: {exc})"
    return (proc.stdout or proc.stderr or "(no output)").strip()[:8000]


def _summarise_npm(raw: str) -> str:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return raw[:2000]
    meta = data.get("metadata", {}).get("vulnerabilities", {})
    if meta:
        return "vulnerabilities: " + ", ".join(f"{k}:{v}" for k, v in meta.items())
    return raw[:2000]
