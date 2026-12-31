"""Benign, scope-gated reconnaissance.

Every function here first asks the :class:`~onyx.security.scope.Scope` whether
the target is authorised and raises :class:`ScopeError` if not. Each makes a
single, ordinary connection — the kind of check a site owner runs against their
own service:

* :func:`http_security_headers` — one GET; reports which hardening headers are
  present or missing.
* :func:`tls_info`              — one TLS handshake; reports the certificate's
  subject, issuer, validity window and SANs.
* :func:`dns_lookup`            — resolves a hostname to addresses.
* :func:`port_check`            — a bounded TCP-connect reachability check on a
  small, explicit list of ports of a single in-scope host.

There is no scanning of ranges, no brute force, no payloads. This is
reconnaissance you are entitled to run on systems you are authorised to test.
"""

from __future__ import annotations

import socket
import ssl
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

from .scope import Scope, target_host

USER_AGENT = "Onyx-Security/1.0 (authorised testing)"
DEFAULT_TIMEOUT = 10

# Response headers that improve a site's security posture.
SECURITY_HEADERS = {
    "strict-transport-security": "Enforces HTTPS (HSTS).",
    "content-security-policy": "Mitigates XSS and injection.",
    "x-content-type-options": "Stops MIME sniffing (nosniff).",
    "x-frame-options": "Mitigates clickjacking.",
    "referrer-policy": "Controls referrer leakage.",
    "permissions-policy": "Restricts powerful browser features.",
    "cross-origin-opener-policy": "Isolates the browsing context.",
}

# A short, conservative set of common service ports.
COMMON_PORTS = (21, 22, 25, 53, 80, 110, 143, 443, 445, 3306, 3389, 5432, 6379, 8080, 8443)
MAX_PORTS = 24


class ScopeError(PermissionError):
    pass


def _authorise(scope: Scope, target: str) -> str:
    ok, reason = scope.check(target)
    if not ok:
        raise ScopeError(reason)
    return target_host(target)


@dataclass
class HeaderReport:
    url: str
    status: int
    present: dict[str, str]
    missing: list[str]
    server: str = ""

    def render(self) -> str:
        out = [f"{self.url} → HTTP {self.status}" + (f"  (server: {self.server})" if self.server else "")]
        out.append("present security headers:")
        out += [f"  + {k}: {v[:120]}" for k, v in self.present.items()] or ["  (none)"]
        out.append("missing recommended headers:")
        out += [f"  - {k} — {SECURITY_HEADERS[k]}" for k in self.missing] or ["  (none — well done)"]
        return "\n".join(out)


def http_security_headers(scope: Scope, url: str, timeout: int = DEFAULT_TIMEOUT) -> HeaderReport:
    if "://" not in url:
        url = "https://" + url
    _authorise(scope, url)
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": USER_AGENT})
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            status = resp.status
    except urllib.error.HTTPError as exc:  # still useful: inspect its headers
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        status = exc.code
    except (urllib.error.URLError, ssl.SSLError, socket.timeout, OSError) as exc:
        raise ConnectionError(f"could not fetch {url}: {exc}")
    present = {k: headers[k] for k in SECURITY_HEADERS if k in headers}
    missing = [k for k in SECURITY_HEADERS if k not in headers]
    return HeaderReport(url=url, status=status, present=present, missing=missing,
                        server=headers.get("server", ""))


@dataclass
class TLSReport:
    host: str
    port: int
    subject: str
    issuer: str
    not_before: str
    not_after: str
    days_left: int
    sans: list[str]
    protocol: str
    cipher: str

    def render(self) -> str:
        return (
            f"{self.host}:{self.port} TLS\n"
            f"  subject   : {self.subject}\n"
            f"  issuer    : {self.issuer}\n"
            f"  valid     : {self.not_before} → {self.not_after} ({self.days_left} days left)\n"
            f"  protocol  : {self.protocol}  cipher: {self.cipher}\n"
            f"  SANs      : {', '.join(self.sans[:20]) or '(none)'}"
        )


def _parse_cert_time(value: str) -> datetime:
    return datetime.strptime(value, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)


def tls_info(scope: Scope, host: str, port: int = 443, timeout: int = DEFAULT_TIMEOUT) -> TLSReport:
    hostname = _authorise(scope, host)
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((hostname, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                proto = ssock.version() or ""
                cipher = (ssock.cipher() or ("", "", 0))[0]
    except (ssl.SSLError, socket.timeout, OSError) as exc:
        raise ConnectionError(f"TLS connection to {hostname}:{port} failed: {exc}")

    def _join(field):
        return ", ".join("=".join(x) for rdn in cert.get(field, ()) for x in rdn)

    not_after = cert.get("notAfter", "")
    days_left = -1
    if not_after:
        try:
            days_left = (_parse_cert_time(not_after) - datetime.now(timezone.utc)).days
        except ValueError:
            days_left = -1
    sans = [v for (t, v) in cert.get("subjectAltName", ()) if t == "DNS"]
    return TLSReport(
        host=hostname, port=port,
        subject=_join("subject"), issuer=_join("issuer"),
        not_before=cert.get("notBefore", ""), not_after=not_after,
        days_left=days_left, sans=sans, protocol=proto, cipher=cipher,
    )


def dns_lookup(scope: Scope, host: str) -> dict:
    hostname = _authorise(scope, host)
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ConnectionError(f"DNS lookup for {hostname} failed: {exc}")
    addresses = sorted({info[4][0] for info in infos})
    return {"host": hostname, "addresses": addresses}


@dataclass
class PortResult:
    host: str
    open_ports: list[int]
    closed_ports: list[int]

    def render(self) -> str:
        return (
            f"{self.host}\n"
            f"  open   : {', '.join(map(str, self.open_ports)) or '(none)'}\n"
            f"  closed : {', '.join(map(str, self.closed_ports)) or '(none)'}"
        )


def port_check(scope: Scope, host: str, ports: list[int] | None = None,
               timeout: float = 2.0) -> PortResult:
    """Bounded TCP-connect reachability check on an in-scope host."""
    hostname = _authorise(scope, host)
    selected = list(ports) if ports else list(COMMON_PORTS)
    if len(selected) > MAX_PORTS:
        raise ValueError(f"refusing to check more than {MAX_PORTS} ports at once")
    open_ports: list[int] = []
    closed_ports: list[int] = []
    for port in selected:
        try:
            with socket.create_connection((hostname, int(port)), timeout=timeout):
                open_ports.append(int(port))
        except (socket.timeout, OSError):
            closed_ports.append(int(port))
    return PortResult(host=hostname, open_ports=sorted(open_ports), closed_ports=sorted(closed_ports))
