"""Static analysis of the operator's own code.

Two read-only passes over the workspace:

* :func:`scan_code`    — flags risky patterns (eval of input, shell=True with
  interpolation, weak hashes, disabled TLS verification, hardcoded ``DEBUG`` in
  prod frameworks, SQL built by string concatenation, …).
* :func:`scan_secrets` — flags things that look like committed credentials
  (API keys, private keys, tokens).

These are heuristics meant to *start* a human review, not replace one. They
run entirely locally and change nothing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

SEVERITIES = ("info", "low", "medium", "high", "critical")
_SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}

SKIP_DIRS = {".git", "__pycache__", ".onyx", "node_modules", ".venv", "venv",
             ".mypy_cache", ".pytest_cache", "dist", "build", ".idea", ".tox"}
TEXT_EXT = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rb", ".php", ".java", ".c",
    ".cpp", ".cs", ".sh", ".bash", ".yaml", ".yml", ".toml", ".ini", ".env",
    ".json", ".txt", ".cfg", ".conf", ".html", ".sql", ".rs", ".kt",
}
MAX_FILE_BYTES = 1_500_000


@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    line: int
    message: str
    recommendation: str = ""
    snippet: str = ""

    def rank(self) -> int:
        return _SEV_RANK.get(self.severity, 0)

    def to_dict(self) -> dict:
        return {
            "rule": self.rule, "severity": self.severity, "path": self.path,
            "line": self.line, "message": self.message,
            "recommendation": self.recommendation, "snippet": self.snippet,
        }


@dataclass
class CodeRule:
    id: str
    severity: str
    pattern: re.Pattern
    message: str
    recommendation: str
    exts: tuple[str, ...] = ()


def _rx(p: str) -> re.Pattern:
    return re.compile(p)


CODE_RULES: list[CodeRule] = [
    CodeRule("py-eval-exec", "high", _rx(r"\b(eval|exec)\s*\("),
             "Use of eval/exec can execute arbitrary code.",
             "Avoid eval/exec; parse or dispatch explicitly.", (".py",)),
    CodeRule("py-pickle-loads", "medium", _rx(r"\bpickle\.loads?\s*\("),
             "Unpickling untrusted data can execute arbitrary code.",
             "Use json or a safe serialiser for untrusted input.", (".py",)),
    CodeRule("py-yaml-load", "high", _rx(r"\byaml\.load\s*\((?![^)]*Loader\s*=\s*yaml\.SafeLoader)"),
             "yaml.load without SafeLoader can construct arbitrary objects.",
             "Use yaml.safe_load.", (".py",)),
    CodeRule("subprocess-shell-true", "high", _rx(r"shell\s*=\s*True"),
             "shell=True with interpolated input risks command injection.",
             "Pass an argument list and shell=False; never interpolate user input.",
             (".py",)),
    CodeRule("os-system", "medium", _rx(r"\bos\.system\s*\("),
             "os.system invokes a shell and is easy to inject into.",
             "Use subprocess with an argument list.", (".py",)),
    CodeRule("tls-verify-off", "high",
             _rx(r"verify\s*=\s*False|CERT_NONE|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true"),
             "TLS certificate verification is disabled.",
             "Enable certificate verification; pin or trust a proper CA.", ()),
    CodeRule("weak-hash", "medium", _rx(r"\b(md5|sha1)\s*\("),
             "MD5/SHA1 are unsuitable for security purposes.",
             "Use SHA-256+ (hashing) or bcrypt/argon2 (passwords).", ()),
    CodeRule("sql-format", "high",
             _rx(r"(execute|query)\s*\(\s*[f\"'].*(%s|%d|\{|\+)\s*", ),
             "SQL appears to be built by string formatting/concatenation.",
             "Use parameterised queries / bound parameters.", ()),
    CodeRule("js-eval", "high", _rx(r"\beval\s*\(|new\s+Function\s*\("),
             "eval / new Function executes arbitrary code.",
             "Avoid dynamic code execution.", (".js", ".ts", ".jsx", ".tsx")),
    CodeRule("js-innerhtml", "medium", _rx(r"\.innerHTML\s*="),
             "Assigning to innerHTML can introduce XSS.",
             "Use textContent or a sanitiser.", (".js", ".ts", ".jsx", ".tsx")),
    CodeRule("django-debug", "medium", _rx(r"\bDEBUG\s*=\s*True"),
             "DEBUG=True leaks internals if shipped to production.",
             "Drive DEBUG from the environment; default to False.", (".py",)),
    CodeRule("flask-debug-run", "medium", _rx(r"\.run\([^)]*debug\s*=\s*True"),
             "Running a web server with debug=True exposes a code console.",
             "Never enable debug in production.", (".py",)),
    CodeRule("bind-all-interfaces", "low", _rx(r"0\.0\.0\.0"),
             "Service may bind to all interfaces.",
             "Bind to localhost unless external exposure is intended.", ()),
    CodeRule("tmp-insecure", "low", _rx(r"/tmp/[A-Za-z0-9_.\-]+"),
             "Predictable /tmp path can enable symlink races.",
             "Use tempfile.mkstemp / NamedTemporaryFile.", ()),
    CodeRule("http-url", "info", _rx(r"http://(?!localhost|127\.0\.0\.1)"),
             "Plain-HTTP URL (no transport encryption).",
             "Prefer https:// for anything sensitive.", ()),
]


# Secret patterns: (id, severity, regex, message)
SECRET_RULES: list[tuple[str, str, re.Pattern, str]] = [
    ("aws-access-key", "critical", _rx(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key id"),
    ("aws-secret", "critical", _rx(r"(?i)aws_secret_access_key\s*[=:]\s*['\"]?[A-Za-z0-9/+=]{40}"),
     "AWS secret access key"),
    ("private-key", "critical", _rx(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
     "Private key block"),
    ("google-api", "high", _rx(r"\bAIza[0-9A-Za-z_\-]{35}\b"), "Google API key"),
    ("slack-token", "high", _rx(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}"), "Slack token"),
    ("github-token", "high", _rx(r"\bgh[pousr]_[0-9A-Za-z]{36,}\b"), "GitHub token"),
    ("stripe-key", "high", _rx(r"\b(sk|rk)_live_[0-9A-Za-z]{16,}\b"), "Stripe live key"),
    ("openai-key", "high", _rx(r"\bsk-[A-Za-z0-9]{20,}\b"), "OpenAI-style API key"),
    ("jwt", "medium", _rx(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
     "JSON Web Token"),
    ("generic-assignment", "medium",
     _rx(r"(?i)\b(password|passwd|secret|api[_-]?key|token|access[_-]?key)\b\s*[=:]\s*['\"][^'\"\s]{8,}['\"]"),
     "Hardcoded credential assignment"),
]

# Reduce false positives on the generic rule.
_PLACEHOLDER = re.compile(
    r"(?i)(example|changeme|your[_-]?|placeholder|dummy|test|xxxx|\.\.\.|<[^>]+>|\$\{|%\(|os\.environ|getenv|process\.env)"
)


def _iter_text_files(root: Path):
    import os

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in TEXT_EXT or name in (".env", "Dockerfile", "Makefile"):
                try:
                    if p.stat().st_size <= MAX_FILE_BYTES:
                        yield p
                except OSError:
                    continue


def _rel(root: Path, p: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def scan_code(root: Path, max_findings: int = 1000) -> list[Finding]:
    root = Path(root)
    findings: list[Finding] = []
    for path in _iter_text_files(root):
        ext = path.suffix.lower()
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            if len(line) > 1000:
                continue
            for rule in CODE_RULES:
                if rule.exts and ext not in rule.exts:
                    continue
                if rule.pattern.search(line):
                    findings.append(Finding(
                        rule=rule.id, severity=rule.severity,
                        path=_rel(root, path), line=n,
                        message=rule.message, recommendation=rule.recommendation,
                        snippet=line.strip()[:200],
                    ))
                    if len(findings) >= max_findings:
                        return findings
    findings.sort(key=lambda f: (-f.rank(), f.path, f.line))
    return findings


def scan_secrets(root: Path, max_findings: int = 1000) -> list[Finding]:
    root = Path(root)
    findings: list[Finding] = []
    for path in _iter_text_files(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            if len(line) > 2000:
                continue
            for sid, sev, rx, msg in SECRET_RULES:
                m = rx.search(line)
                if not m:
                    continue
                if sid == "generic-assignment" and _PLACEHOLDER.search(line):
                    continue
                # for the generic/openai rules, require some entropy to cut noise
                if sid in ("generic-assignment", "openai-key"):
                    token = m.group(0)
                    if _shannon_entropy(token) < 3.0:
                        continue
                findings.append(Finding(
                    rule=sid, severity=sev, path=_rel(root, path), line=n,
                    message=f"Possible {msg} committed to the repository.",
                    recommendation="Rotate the credential and move it to a secret manager / env var.",
                    snippet=_redact(line.strip())[:200],
                ))
                if len(findings) >= max_findings:
                    return findings
    findings.sort(key=lambda f: (-f.rank(), f.path, f.line))
    return findings


def _redact(line: str) -> str:
    # Mask long runs so the report does not itself leak the secret.
    return re.sub(r"[A-Za-z0-9/+=_\-]{12,}", lambda m: m.group(0)[:4] + "…[redacted]", line)
