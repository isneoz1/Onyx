from __future__ import annotations

from onyx.security.scope import Scope, load_scope, target_host


def test_target_host_extraction():
    assert target_host("https://sub.example.com/path?q=1") == "sub.example.com"
    assert target_host("example.com:8443") == "example.com"
    assert target_host("http://user:pw@host.test/") == "host.test"
    assert target_host("10.0.0.5") == "10.0.0.5"


def test_empty_scope_fails_closed():
    s = Scope()
    ok, reason = s.check("example.com")
    assert not ok
    assert "no scope" in reason.lower()


def test_exact_and_subdomain_match():
    s = Scope(in_scope=["example.com"])
    assert s.check("example.com")[0]
    assert s.check("api.example.com")[0]
    assert not s.check("notexample.com")[0]
    assert not s.check("example.org")[0]


def test_wildcard_domain():
    s = Scope(in_scope=["*.example.com"])
    assert s.check("a.example.com")[0]
    assert s.check("example.com")[0]
    assert not s.check("example.net")[0]


def test_cidr_match():
    s = Scope(in_scope=["10.0.0.0/24"])
    assert s.check("10.0.0.17")[0]
    assert not s.check("10.0.1.17")[0]


def test_out_of_scope_wins():
    s = Scope(in_scope=["*.example.com"], out_of_scope=["secret.example.com"])
    assert not s.check("secret.example.com")[0]
    assert s.check("public.example.com")[0]


def test_require_raises_when_denied():
    s = Scope(in_scope=["example.com"])
    try:
        s.require("evil.test")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_load_scope_file(tmp_path):
    f = tmp_path / "scope.txt"
    f.write_text("# authorised\nexample.com\n*.test.internal\n!admin.example.com\n", encoding="utf-8")
    s = load_scope(scope_file=f)
    assert "example.com" in s.in_scope
    assert "*.test.internal" in s.in_scope
    assert "admin.example.com" in s.out_of_scope
    assert not s.check("admin.example.com")[0]
