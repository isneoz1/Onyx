from __future__ import annotations

from onyx.security.scan import scan_code, scan_secrets


def test_code_scan_flags_eval_and_shell(tmp_path):
    (tmp_path / "bad.py").write_text(
        "import os\n"
        "def run(x):\n"
        "    eval(x)\n"
        "    os.system('ls ' + x)\n"
        "    subprocess.run(cmd, shell=True)\n",
        encoding="utf-8",
    )
    findings = scan_code(tmp_path)
    rules = {f.rule for f in findings}
    assert "py-eval-exec" in rules
    assert "os-system" in rules
    assert "subprocess-shell-true" in rules
    # findings are sorted most severe first
    assert findings[0].rank() >= findings[-1].rank()


def test_code_scan_flags_disabled_tls(tmp_path):
    (tmp_path / "net.py").write_text("requests.get(url, verify=False)\n", encoding="utf-8")
    rules = {f.rule for f in scan_code(tmp_path)}
    assert "tls-verify-off" in rules


def test_secret_scan_detects_private_key_and_aws(tmp_path):
    (tmp_path / "leak.txt").write_text(
        "-----BEGIN RSA PRIVATE KEY-----\nAAAA\n-----END RSA PRIVATE KEY-----\n"
        "AKIAIOSFODNN7EXAMPLE\n",
        encoding="utf-8",
    )
    findings = scan_secrets(tmp_path)
    rules = {f.rule for f in findings}
    assert "private-key" in rules
    assert "aws-access-key" in rules


def test_secret_scan_ignores_placeholders(tmp_path):
    (tmp_path / "conf.py").write_text('password = "changeme"\napi_key = os.environ["API_KEY"]\n', encoding="utf-8")
    findings = scan_secrets(tmp_path)
    assert all(f.rule != "generic-assignment" for f in findings)


def test_secret_output_is_redacted(tmp_path):
    (tmp_path / "t.txt").write_text("AKIAIOSFODNN7EXAMPLE\n", encoding="utf-8")
    findings = scan_secrets(tmp_path)
    assert findings
    assert "redacted" in findings[0].snippet.lower()


def test_clean_tree_has_no_secret_findings(tmp_path):
    (tmp_path / "ok.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    assert scan_secrets(tmp_path) == []
