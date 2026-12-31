"""Session persistence: save a conversation and resume it later.

Sessions are JSON files under ``<workspace>/.onyx/sessions`` (falling back to
``~/.onyx/sessions`` when the workspace is not writable). Each holds the full
message list plus a little metadata, so a conversation can be picked up exactly
where it left off.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .memory import onyx_home


def _sessions_dir(workspace: Path | None) -> Path:
    if workspace is not None:
        candidate = Path(workspace) / ".onyx" / "sessions"
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            pass
    fallback = onyx_home() / "sessions"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    model: str = ""
    provider: str = ""
    workspace: str = "."
    messages: list[dict] = field(default_factory=list)

    def touch(self) -> None:
        self.updated = time.time()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "created": self.created,
            "updated": self.updated,
            "model": self.model,
            "provider": self.provider,
            "workspace": self.workspace,
            "messages": self.messages,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        s = cls(
            id=data.get("id", uuid.uuid4().hex[:12]),
            title=data.get("title", ""),
            created=data.get("created", time.time()),
            updated=data.get("updated", time.time()),
            model=data.get("model", ""),
            provider=data.get("provider", ""),
            workspace=data.get("workspace", "."),
            messages=list(data.get("messages", [])),
        )
        return s


class SessionStore:
    def __init__(self, workspace: Path | None = None):
        self.dir = _sessions_dir(workspace)

    def path_for(self, session_id: str) -> Path:
        return self.dir / f"{session_id}.json"

    def save(self, session: Session) -> Path:
        session.touch()
        if not session.title:
            session.title = self._derive_title(session)
        path = self.path_for(session.id)
        path.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
        return path

    def load(self, session_id: str) -> Session | None:
        path = self.path_for(session_id)
        if not path.is_file():
            # allow prefix match
            matches = list(self.dir.glob(f"{session_id}*.json"))
            if not matches:
                return None
            path = matches[0]
        try:
            return Session.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            return None

    def latest(self) -> Session | None:
        sessions = self.list()
        return self.load(sessions[0]["id"]) if sessions else None

    def list(self) -> list[dict]:
        out: list[dict] = []
        for path in self.dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            out.append({
                "id": data.get("id", path.stem),
                "title": data.get("title", "(untitled)"),
                "updated": data.get("updated", 0),
                "messages": len(data.get("messages", [])),
                "model": data.get("model", ""),
            })
        out.sort(key=lambda d: d["updated"], reverse=True)
        return out

    @staticmethod
    def _derive_title(session: Session) -> str:
        for m in session.messages:
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                text = m["content"].strip().replace("\n", " ")
                return (text[:48] + "…") if len(text) > 48 else text or "(untitled)"
        return "(untitled)"
