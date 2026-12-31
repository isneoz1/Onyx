from __future__ import annotations

import pytest

from onyx.security import recon
from onyx.security.scope import Scope


def test_out_of_scope_refused_before_network():
    scope = Scope(in_scope=["example.com"])
    with pytest.raises(recon.ScopeError):
        recon.http_security_headers(scope, "https://not-authorised.test")
    with pytest.raises(recon.ScopeError):
        recon.tls_info(scope, "not-authorised.test")
    with pytest.raises(recon.ScopeError):
        recon.dns_lookup(scope, "not-authorised.test")
    with pytest.raises(recon.ScopeError):
        recon.port_check(scope, "not-authorised.test")


def test_empty_scope_refuses_everything():
    scope = Scope()
    with pytest.raises(recon.ScopeError):
        recon.dns_lookup(scope, "example.com")


def test_dns_lookup_localhost_in_scope():
    scope = Scope(in_scope=["localhost"])
    info = recon.dns_lookup(scope, "localhost")
    assert info["host"] == "localhost"
    assert any(a.startswith("127.") or a == "::1" for a in info["addresses"])


def test_port_check_localhost_closed_ports():
    scope = Scope(in_scope=["127.0.0.1"])
    result = recon.port_check(scope, "127.0.0.1", ports=[59999, 59998], timeout=0.5)
    assert set(result.closed_ports) == {59998, 59999}
    assert result.open_ports == []


def test_port_check_refuses_too_many_ports():
    scope = Scope(in_scope=["127.0.0.1"])
    with pytest.raises(ValueError):
        recon.port_check(scope, "127.0.0.1", ports=list(range(100)))
