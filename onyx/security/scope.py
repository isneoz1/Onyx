"""The authorisation boundary.

A :class:`Scope` is the list of targets the operator is allowed to test, plus
an explicit out-of-scope deny list. Every network action in Onyx's security
toolkit asks the scope first; a target that is not in scope — or that is on the
deny list — is refused.

The scope fails **closed**: an empty scope means *nothing* is authorised. This
is intentional. Authorisation is an affirmative act.

Scope sources (merged):

* an ``onyx.toml`` ``[security]`` table (``in_scope`` / ``out_of_scope``);
* a plain-text scope file — one target per line, ``#`` comments, a leading
  ``!`` marks an out-of-scope entry.

Target forms understood: exact hostnames, ``*.example.com`` wildcard domains
(matches the apex and any subdomain), bare domains (also matches subdomains),
single IPs, and CIDR ranges (``10.0.0.0/8``).
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def target_host(target: str) -> str:
    """Reduce a URL / host:port / bare host to just the hostname or IP."""
    target = (target or "").strip()
    if not target:
        return ""
    if "://" in target:
        target = urlsplit(target).netloc or urlsplit(target).path
    # strip credentials
    if "@" in target:
        target = target.rsplit("@", 1)[1]
    # strip port, but keep bracketed IPv6
    if target.startswith("["):
        return target[1: target.find("]")] if "]" in target else target
    if target.count(":") == 1:
        target = target.split(":", 1)[0]
    return target.strip("/").lower()


def _as_ip(value: str):
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _as_net(value: str):
    try:
        return ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None


def _matches(host: str, pattern: str) -> bool:
    host = host.lower().strip()
    pattern = pattern.lower().strip()
    if not host or not pattern:
        return False
    if pattern == "*":  # explicit "everything" — only ever used knowingly
        return True

    ip = _as_ip(host)
    net = _as_net(pattern)
    if ip is not None and net is not None:
        try:
            return ip in net
        except TypeError:  # v4 vs v6 mismatch
            return False
    if ip is not None and _as_ip(pattern) is not None:
        return ip == _as_ip(pattern)

    # domain matching
    if pattern.startswith("*."):
        base = pattern[2:]
        return host == base or host.endswith("." + base)
    if pattern == host:
        return True
    # a bare domain also authorises its subdomains
    return host.endswith("." + pattern)


@dataclass
class Scope:
    in_scope: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    source: str = ""

    def is_empty(self) -> bool:
        return not self.in_scope

    def check(self, target: str) -> tuple[bool, str]:
        """Return (allowed, reason)."""
        host = target_host(target)
        if not host:
            return False, "empty target"
        if self.is_empty():
            return False, (
                "no scope is defined — declare the hosts you are authorised to "
                "test (onyx.toml [security].in_scope or a scope file) first"
            )
        for pat in self.out_of_scope:
            if _matches(host, pat):
                return False, f"{host} is explicitly out of scope ({pat})"
        for pat in self.in_scope:
            if _matches(host, pat):
                return True, f"{host} is in scope ({pat})"
        return False, f"{host} is not in the authorised scope"

    def require(self, target: str) -> str:
        """Raise ValueError if the target is not authorised; else return host."""
        ok, reason = self.check(target)
        if not ok:
            raise ValueError(reason)
        return target_host(target)

    def render(self) -> str:
        lines = [f"Authorised scope ({self.source or 'inline'}):"]
        for p in self.in_scope:
            lines.append(f"  + {p}")
        for p in self.out_of_scope:
            lines.append(f"  - {p}  (denied)")
        if self.is_empty():
            lines.append("  (empty — no network targets authorised)")
        return "\n".join(lines)


def parse_scope_file(path: Path) -> tuple[list[str], list[str]]:
    allow: list[str] = []
    deny: list[str] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            deny.append(line[1:].strip())
        else:
            allow.append(line)
    return allow, deny


def load_scope(
    in_scope: list[str] | None = None,
    out_of_scope: list[str] | None = None,
    scope_file: str | Path | None = None,
) -> Scope:
    allow = list(in_scope or [])
    deny = list(out_of_scope or [])
    source = "inline" if (allow or deny) else ""
    if scope_file:
        path = Path(scope_file).expanduser()
        if path.is_file():
            f_allow, f_deny = parse_scope_file(path)
            allow += f_allow
            deny += f_deny
            source = str(path)
    # de-duplicate, keep order
    allow = list(dict.fromkeys(allow))
    deny = list(dict.fromkeys(deny))
    return Scope(in_scope=allow, out_of_scope=deny, source=source)
