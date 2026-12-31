"""Message and tool-call primitives shared across the whole agent.

Messages are plain JSON-serialisable dicts so a whole conversation can be
written to a session file and read back without any custom codec. Helper
constructors keep the shape consistent in one place.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass
class ToolCall:
    """A single tool invocation requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "arguments": self.arguments}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolCall":
        args = data.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                args = {"_raw": args}
        return cls(id=data.get("id", ""), name=data.get("name", ""), arguments=args or {})


# --- message constructors -------------------------------------------------

def system(text: str) -> dict[str, Any]:
    return {"role": "system", "content": text}


def user(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}


def assistant(text: str = "", tool_calls: Iterable[ToolCall] | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": text or ""}
    calls = list(tool_calls or [])
    if calls:
        msg["tool_calls"] = [c.to_dict() for c in calls]
    return msg


def tool_result(call: ToolCall, content: str, ok: bool = True) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "ok": bool(ok),
        "content": content,
    }


def tool_calls_of(message: dict[str, Any]) -> list[ToolCall]:
    """Return the tool calls attached to an assistant message, if any."""
    raw = message.get("tool_calls") or []
    return [ToolCall.from_dict(c) for c in raw]


def text_of(message: dict[str, Any]) -> str:
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    # Defensive: some providers model content as a list of parts.
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part["text"]))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return str(content)
