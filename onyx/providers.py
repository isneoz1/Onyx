"""Model providers.

A provider turns a list of messages (and the available tool schemas) into a
stream of events. The agent consumes that stream, renders text as it arrives
and collects any tool calls.

Four kinds ship in the box:

* ``anthropic``          — the Anthropic Messages API.
* ``openai``             — the OpenAI Chat Completions API.
* ``openai-compatible``  — any endpoint speaking the Chat Completions dialect
                           (OpenRouter, Together, Groq, vLLM, LM Studio, Ollama…).
* ``offline``            — a deterministic, network-free provider used for the
                           built-in demo and the test suite.

Only the Python standard library is used for networking, so Onyx installs and
runs with no required third-party package.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

from .config import Config, ProviderConfig
from .messages import ToolCall

# --------------------------------------------------------------------------
# Event model
# --------------------------------------------------------------------------

@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCallEvent:
    call: ToolCall


@dataclass
class UsageEvent:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ErrorEvent:
    message: str


Event = TextDelta | ToolCallEvent | UsageEvent | ErrorEvent


class ProviderError(Exception):
    pass


# --------------------------------------------------------------------------
# Base + HTTP helpers
# --------------------------------------------------------------------------

class Provider:
    name: str = "provider"
    model: str = ""

    def stream(self, messages: list[dict], tools: list[dict] | None = None,
               *, temperature: float = 0.0, max_tokens: int = 4096,
               extra_params: dict | None = None) -> Iterator[Event]:
        raise NotImplementedError


def _http_post(url: str, headers: dict[str, str], payload: dict, timeout: int = 300):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    for key, value in headers.items():
        req.add_header(key, value)
    req.add_header("Content-Type", "application/json")
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ProviderError(f"HTTP {exc.code} from {url}: {detail[:500]}")
    except urllib.error.URLError as exc:
        raise ProviderError(f"cannot reach {url}: {exc.reason}")


def _iter_sse(resp) -> Iterator[str]:
    """Yield the ``data:`` payloads of a text/event-stream response."""
    for raw in resp:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("data:"):
            yield line[len("data:"):].strip()


# --------------------------------------------------------------------------
# OpenAI / OpenAI-compatible
# --------------------------------------------------------------------------

class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, model: str, base_url: str, api_key: str = "",
                 extra_headers: dict[str, str] | None = None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.extra_headers = extra_headers or {}

    def _headers(self) -> dict[str, str]:
        h = dict(self.extra_headers)
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _tools_payload(self, tools: list[dict] | None) -> list[dict] | None:
        if not tools:
            return None
        return [{"type": "function", "function": t} for t in tools]

    @staticmethod
    def _to_openai_messages(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "tool":
                out.append({
                    "role": "tool",
                    "tool_call_id": m.get("tool_call_id", ""),
                    "content": m.get("content", ""),
                })
            elif role == "assistant" and m.get("tool_calls"):
                out.append({
                    "role": "assistant",
                    "content": m.get("content") or None,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c.get("arguments", {}))},
                        }
                        for c in m["tool_calls"]
                    ],
                })
            else:
                out.append({"role": role, "content": m.get("content", "")})
        return out

    def stream(self, messages, tools=None, *, temperature=0.0, max_tokens=4096, extra_params=None):
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._to_openai_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if extra_params:
            payload.update(extra_params)
            # reasoning models reject custom sampling params
            if "reasoning_effort" in extra_params:
                payload.pop("temperature", None)
        tp = self._tools_payload(tools)
        if tp:
            payload["tools"] = tp
        resp = _http_post(f"{self.base_url}/chat/completions", self._headers(), payload)

        # Accumulate streamed tool-call fragments by index.
        pending: dict[int, dict] = {}
        for data in _iter_sse(resp):
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if chunk.get("usage"):
                u = chunk["usage"]
                yield UsageEvent(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
            for choice in chunk.get("choices", []):
                delta = choice.get("delta", {})
                if delta.get("content"):
                    yield TextDelta(delta["content"])
                for tc in delta.get("tool_calls", []) or []:
                    idx = tc.get("index", 0)
                    slot = pending.setdefault(idx, {"id": "", "name": "", "args": ""})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function", {})
                    if fn.get("name"):
                        slot["name"] = fn["name"]
                    if fn.get("arguments"):
                        slot["args"] += fn["arguments"]
        for idx in sorted(pending):
            slot = pending[idx]
            if slot["name"]:
                yield ToolCallEvent(ToolCall.from_dict(
                    {"id": slot["id"] or f"call_{idx}", "name": slot["name"], "arguments": slot["args"]}
                ))


# --------------------------------------------------------------------------
# Anthropic
# --------------------------------------------------------------------------

class AnthropicProvider(Provider):
    name = "anthropic"
    API_VERSION = "2023-06-01"

    def __init__(self, model: str, base_url: str, api_key: str = "",
                 extra_headers: dict[str, str] | None = None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.extra_headers = extra_headers or {}

    def _headers(self) -> dict[str, str]:
        h = {"anthropic-version": self.API_VERSION, **self.extra_headers}
        if self.api_key:
            h["x-api-key"] = self.api_key
        return h

    @staticmethod
    def _split(messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts: list[str] = []
        conv: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "system":
                system_parts.append(m.get("content", ""))
            elif role == "tool":
                conv.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": m.get("tool_call_id", ""),
                        "content": m.get("content", ""),
                        "is_error": not m.get("ok", True),
                    }],
                })
            elif role == "assistant" and m.get("tool_calls"):
                blocks: list[dict] = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for c in m["tool_calls"]:
                    blocks.append({
                        "type": "tool_use",
                        "id": c["id"],
                        "name": c["name"],
                        "input": c.get("arguments", {}),
                    })
                conv.append({"role": "assistant", "content": blocks})
            else:
                conv.append({"role": role, "content": m.get("content", "")})
        return "\n\n".join(p for p in system_parts if p), conv

    def stream(self, messages, tools=None, *, temperature=0.0, max_tokens=4096, extra_params=None):
        system, conv = self._split(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": conv,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if extra_params:
            payload.update(extra_params)
            # extended thinking requires temperature=1 and headroom over the budget
            if "thinking" in extra_params:
                payload["temperature"] = 1.0
                budget = extra_params["thinking"].get("budget_tokens", 0)
                payload["max_tokens"] = max(max_tokens, budget + 1024)
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {"name": t["name"], "description": t.get("description", ""),
                 "input_schema": t.get("parameters", {"type": "object", "properties": {}})}
                for t in tools
            ]
        resp = _http_post(f"{self.base_url}/v1/messages", self._headers(), payload)

        blocks: dict[int, dict] = {}
        in_tokens = 0
        out_tokens = 0
        for data in _iter_sse(resp):
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            etype = event.get("type")
            if etype == "message_start":
                usage = event.get("message", {}).get("usage", {})
                in_tokens = usage.get("input_tokens", 0)
            elif etype == "content_block_start":
                idx = event.get("index", 0)
                block = event.get("content_block", {})
                if block.get("type") == "tool_use":
                    blocks[idx] = {"id": block.get("id", ""), "name": block.get("name", ""), "json": ""}
            elif etype == "content_block_delta":
                idx = event.get("index", 0)
                delta = event.get("delta", {})
                if delta.get("type") == "text_delta":
                    yield TextDelta(delta.get("text", ""))
                elif delta.get("type") == "input_json_delta":
                    if idx in blocks:
                        blocks[idx]["json"] += delta.get("partial_json", "")
            elif etype == "message_delta":
                out_tokens = event.get("usage", {}).get("output_tokens", out_tokens)
            elif etype == "message_stop":
                break
        for idx in sorted(blocks):
            b = blocks[idx]
            yield ToolCallEvent(ToolCall.from_dict(
                {"id": b["id"], "name": b["name"], "arguments": b["json"] or "{}"}
            ))
        yield UsageEvent(in_tokens, out_tokens)


# --------------------------------------------------------------------------
# Google Gemini
# --------------------------------------------------------------------------

class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, model: str, base_url: str, api_key: str = "",
                 extra_headers: dict[str, str] | None = None):
        self.model = model
        self.base_url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        self.api_key = api_key
        self.extra_headers = extra_headers or {}

    @staticmethod
    def _translate(messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts: list[str] = []
        contents: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "system":
                system_parts.append(m.get("content", ""))
            elif role == "tool":
                contents.append({"role": "user", "parts": [{
                    "functionResponse": {
                        "name": m.get("name", "tool"),
                        "response": {"content": m.get("content", "")},
                    }
                }]})
            elif role == "assistant" and m.get("tool_calls"):
                parts: list[dict] = []
                if m.get("content"):
                    parts.append({"text": m["content"]})
                for c in m["tool_calls"]:
                    parts.append({"functionCall": {"name": c["name"], "args": c.get("arguments", {})}})
                contents.append({"role": "model", "parts": parts})
            else:
                gem_role = "model" if role == "assistant" else "user"
                contents.append({"role": gem_role, "parts": [{"text": m.get("content", "")}]})
        return "\n\n".join(p for p in system_parts if p), contents

    def stream(self, messages, tools=None, *, temperature=0.0, max_tokens=4096, extra_params=None):
        system, contents = self._translate(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t.get("description", ""),
                 "parameters": t.get("parameters", {"type": "object", "properties": {}})}
                for t in tools
            ]}]
        if extra_params:
            payload["generationConfig"].update(extra_params)
        url = f"{self.base_url}/models/{self.model}:streamGenerateContent?alt=sse&key={self.api_key}"
        resp = _http_post(url, self.extra_headers, payload)

        idx = 0
        for data in _iter_sse(resp):
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            for cand in chunk.get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    if "text" in part:
                        yield TextDelta(part["text"])
                    elif "functionCall" in part:
                        fc = part["functionCall"]
                        idx += 1
                        yield ToolCallEvent(ToolCall.from_dict(
                            {"id": f"call_{idx}", "name": fc.get("name", ""), "arguments": fc.get("args", {})}
                        ))
            usage = chunk.get("usageMetadata")
            if usage:
                yield UsageEvent(usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0))


# --------------------------------------------------------------------------
# Offline / scripted
# --------------------------------------------------------------------------

@dataclass
class OfflineProvider(Provider):
    """A deterministic provider that needs no network.

    Without a script it behaves as a tiny, honest assistant: it never invents
    tool results, it simply explains that no live model is configured and
    echoes a short acknowledgement. With a ``script`` (list of turns) it drives
    the agent loop deterministically — this is what the test-suite uses.

    A *turn* is a dict: ``{"text": "...", "tool_calls": [ToolCall, ...]}``.
    """

    name: str = "offline"
    model: str = "onyx-offline"
    script: list[dict] = field(default_factory=list)
    _cursor: int = 0

    def stream(self, messages, tools=None, *, temperature=0.0, max_tokens=4096, extra_params=None):
        if self.script:
            turn = self.script[min(self._cursor, len(self.script) - 1)]
            self._cursor += 1
            text = turn.get("text", "")
            if text:
                for piece in _chunks(text, 24):
                    yield TextDelta(piece)
            for call in turn.get("tool_calls", []) or []:
                if isinstance(call, ToolCall):
                    yield ToolCallEvent(call)
                else:
                    yield ToolCallEvent(ToolCall.from_dict(call))
            yield UsageEvent(len(str(messages)) // 4, max(1, len(text) // 4))
            return

        last_user = next((m.get("content", "") for m in reversed(messages) if m["role"] == "user"), "")
        reply = (
            "Onyx is running with the offline provider, so there is no live model to reason "
            "with. Configure a provider in onyx.toml (or set ANTHROPIC_API_KEY / OPENAI_API_KEY) "
            "and switch to it with /provider to get real answers.\n\n"
            f"You said: {last_user.strip()[:400]}"
        )
        for piece in _chunks(reply, 24):
            yield TextDelta(piece)
        yield UsageEvent(len(str(messages)) // 4, len(reply) // 4)


def _chunks(text: str, size: int) -> Iterable[str]:
    for i in range(0, len(text), size):
        yield text[i:i + size]


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------

def build_provider(config: Config) -> Provider:
    pc: ProviderConfig = config.provider_config()
    key = pc.resolve_key()
    if pc.kind == "offline":
        return OfflineProvider(model=config.model)
    if pc.kind == "anthropic":
        if not key:
            raise ProviderError(
                "no Anthropic API key found. Set ANTHROPIC_API_KEY or add api_key to the provider config."
            )
        return AnthropicProvider(config.model, pc.base_url or "https://api.anthropic.com", key, pc.extra_headers)
    if pc.kind == "gemini":
        if not key:
            raise ProviderError("no Gemini API key found. Set GEMINI_API_KEY or add api_key to the provider config.")
        return GeminiProvider(config.model, pc.base_url or "https://generativelanguage.googleapis.com/v1beta", key, pc.extra_headers)
    if pc.kind in ("openai", "openai-compatible"):
        if not pc.base_url:
            raise ProviderError(f"provider '{config.provider}' has no base_url configured.")
        if pc.kind == "openai" and not key:
            raise ProviderError("no OpenAI API key found. Set OPENAI_API_KEY or add api_key to the provider config.")
        return OpenAIProvider(config.model, pc.base_url, key, pc.extra_headers)
    raise ProviderError(f"unknown provider kind: {pc.kind!r}")
