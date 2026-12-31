"""Onyx security toolkit — for *authorised*, *scoped* ethical-security work.

This package gives Onyx a set of tools aimed at defensive security and
authorised penetration testing. Everything that touches the network is gated
by an explicit :class:`~onyx.security.scope.Scope`: if a target is not inside a
scope the operator has declared, the action is refused before any packet is
sent. With no scope declared, network reconnaissance is not even offered.

What lives here, on purpose:

* ``scope``  — the authorisation boundary; the cornerstone of safe use.
* ``scan``   — static analysis of the operator's own code: vulnerable patterns
               and committed secrets.
* ``recon``  — benign, single-connection reconnaissance (HTTP security headers,
               TLS certificate facts, DNS, limited port reachability), each
               refused unless the target is in scope.
* ``report`` — turn findings into a readable Markdown report.
* ``tools``  — expose the above to the agent as ordinary Onyx tools.

What deliberately does **not** live here: exploitation frameworks, credential
attacks, phishing, fake-identity generation, detection evasion, or any mass /
unscoped targeting. Onyx is a tool for people who have permission to test the
systems they point it at.
"""

from __future__ import annotations

from .scan import Finding, scan_code, scan_secrets
from .scope import Scope, load_scope, target_host

__all__ = [
    "Scope",
    "load_scope",
    "target_host",
    "Finding",
    "scan_code",
    "scan_secrets",
]
