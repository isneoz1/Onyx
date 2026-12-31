"""Operator memory — small, human-readable facts Onyx should remember.

Stored as JSON at ``~/.onyx/memory.json`` (override with ``$ONYX_HOME``). The
model is given a compact rendering of this at the start of each session so it
can address the operator by name and respect stated preferences.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def onyx_home() -> Path:
    base = os.environ.get("ONYX_HOME")
    path = Path(base).expanduser() if base else Path.home() / ".onyx"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Memory:
    name: str = ""
    facts: list[str] = field(default_factory=list)
    preferences: dict[str, str] = field(default_factory=dict)
    path: Path | None = None

    @classmethod
    def load(cls, path: Path | None = None) -> "Memory":
        path = path or (onyx_home() / "memory.json")
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        else:
            data = {}
        return cls(
            name=str(data.get("name", "")),
            facts=[str(f) for f in data.get("facts", [])],
            preferences={str(k): str(v) for k, v in (data.get("preferences") or {}).items()},
            path=path,
        )

    def save(self) -> None:
        if self.path is None:
            self.path = onyx_home() / "memory.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {"name": self.name, "facts": self.facts, "preferences": self.preferences},
                indent=2,
            ),
            encoding="utf-8",
        )

    def add_fact(self, fact: str) -> None:
        fact = fact.strip()
        if fact and fact not in self.facts:
            self.facts.append(fact)

    def set_preference(self, key: str, value: str) -> None:
        self.preferences[key.strip()] = value.strip()

    def forget(self, needle: str) -> int:
        before = len(self.facts)
        self.facts = [f for f in self.facts if needle.lower() not in f.lower()]
        return before - len(self.facts)

    def is_empty(self) -> bool:
        return not (self.name or self.facts or self.preferences)

    def render(self) -> str:
        if self.is_empty():
            return ""
        lines = ["What Onyx remembers about the operator:"]
        if self.name:
            lines.append(f"- Name: {self.name}")
        for fact in self.facts:
            lines.append(f"- {fact}")
        for key, value in self.preferences.items():
            lines.append(f"- Preference · {key}: {value}")
        return "\n".join(lines)
