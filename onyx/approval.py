"""The approval layer — the part that keeps Onyx safe to run.

Every side-effecting action (writing a file, running a shell command) passes
through an :class:`ApprovalPolicy`. The policy decides, based on the current
mode, whether the action is allowed outright, must be confirmed by the human,
or is forbidden.

Modes:

* ``readonly`` — the agent may read and search, but never write or run commands.
* ``ask``      — writes and commands require explicit human confirmation.
* ``auto``     — writes and commands proceed without asking (the agent still
                 cannot escape the workspace, and clearly destructive commands
                 are always confirmed).

This is deliberately a real gate, not a decorative one: there is no mode that
removes the workspace boundary, and ``auto`` still stops to confirm the handful
of commands most likely to cause irreversible damage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class Decision(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    DENY = "deny"


# Commands that are always confirmed, even in ``auto`` mode, because a mistake
# is hard or impossible to undo. Matched against the command string.
DANGEROUS_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\brm\s+(-[a-z]*\s+)*(-rf|-fr|-r\b.*-f|--recursive)",
        r"\brm\s+-[a-z]*f[a-z]*\b",
        r"\bgit\s+push\b.*--force|\bgit\s+push\s+-f\b",
        r"\bgit\s+reset\s+--hard\b",
        r"\bgit\s+clean\b.*-[a-z]*f",
        r"\b(mkfs|dd)\b",
        r">\s*/dev/sd",
        r":\(\)\s*\{.*\};:",            # fork bomb
        r"\bchmod\s+-R\s+777\b",
        r"\bshutdown\b|\breboot\b|\bhalt\b|\bpoweroff\b",
        r"\bformat\b\s+[a-z]:",          # windows format
        r"\bRemove-Item\b.*-Recurse.*-Force|\bRemove-Item\b.*-Force.*-Recurse",
        r"\bsudo\b\s+rm\b",
        r"\bcurl\b.*\|\s*(sudo\s+)?(sh|bash)\b",  # curl | sh
        r"\bwget\b.*\|\s*(sudo\s+)?(sh|bash)\b",
    )
)


def is_dangerous(command: str) -> bool:
    return any(p.search(command) for p in DANGEROUS_PATTERNS)


@dataclass
class ApprovalPolicy:
    """Decides whether side-effecting actions may proceed.

    ``confirm`` is a callback ``(kind, detail) -> bool``. When ``None`` (for
    example in tests or ``-p`` one-shot mode), a required confirmation defaults
    to *deny* unless ``assume_yes`` is set.
    """

    mode: str = "ask"
    confirm: Callable[[str, str], bool] | None = None
    assume_yes: bool = False
    _audit: list[dict] = field(default_factory=list)

    # -- policy ------------------------------------------------------------
    def decide_write(self, path: str) -> Decision:
        if self.mode == "readonly":
            return Decision.DENY
        if self.mode == "auto":
            return Decision.ALLOW
        return Decision.CONFIRM

    def decide_command(self, command: str) -> Decision:
        if self.mode == "readonly":
            return Decision.DENY
        if is_dangerous(command):
            return Decision.CONFIRM
        if self.mode == "auto":
            return Decision.ALLOW
        return Decision.CONFIRM

    # -- enforcement -------------------------------------------------------
    def allow_write(self, path: str) -> tuple[bool, str]:
        return self._enforce(self.decide_write(path), "write", path)

    def allow_command(self, command: str) -> tuple[bool, str]:
        return self._enforce(self.decide_command(command), "command", command)

    def _enforce(self, decision: Decision, kind: str, detail: str) -> tuple[bool, str]:
        if decision is Decision.ALLOW:
            self._record(kind, detail, "allow")
            return True, ""
        if decision is Decision.DENY:
            reason = f"blocked by approval mode '{self.mode}'"
            self._record(kind, detail, "deny", reason)
            return False, reason
        # CONFIRM
        if self.confirm is not None:
            ok = bool(self.confirm(kind, detail))
        else:
            ok = self.assume_yes
        self._record(kind, detail, "allow" if ok else "deny",
                     "" if ok else "declined")
        return (ok, "" if ok else "declined by operator")

    def _record(self, kind: str, detail: str, outcome: str, reason: str = "") -> None:
        self._audit.append(
            {"kind": kind, "detail": detail, "outcome": outcome, "reason": reason}
        )

    @property
    def audit(self) -> list[dict]:
        return list(self._audit)
