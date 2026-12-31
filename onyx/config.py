"""Configuration loading and resolution.

Resolution order (later wins):

1. Built-in defaults.
2. A TOML file: ``$ONYX_CONFIG``, else ``./onyx.toml``, else
   ``~/.config/onyx/onyx.toml``.
3. Environment variables (API keys only).
4. Explicit overrides passed on the command line.

Secrets are **never** written to disk by Onyx. API keys are read from the
environment (``ANTHROPIC_API_KEY``, ``OPENAI_API_KEY`` or a provider-specific
``api_key_env``) at runtime.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .effort import normalise as _normalise_effort
from .usage import DEFAULT_PRICING

# Approval modes, from most to least restrictive.
MODES = ("readonly", "ask", "auto")

DEFAULT_SYSTEM_PROMPT = """\
You are Onyx, an autonomous coding agent created by NeoZ that works inside the \
user's terminal and project directory.

Operating principles:
- Be direct and concise. Explain what you are about to do, then do it.
- Prefer acting with your tools over describing what could be done. Read files \
before you edit them; verify changes after you make them.
- Make the smallest change that fully solves the task. Match the surrounding \
code's style and conventions.
- When a command could be destructive or irreversible, say so and let the \
approval layer handle consent.
- If you are blocked or uncertain, ask a specific question instead of guessing.
- Stop when the task is done. Summarise what changed.

You are a general-purpose software engineering assistant. You do not help with \
wrongdoing; decline clearly and offer a safe, constructive alternative when a \
request would require it.
"""


@dataclass
class ProviderConfig:
    """How to reach one model provider."""

    kind: str = "openai-compatible"  # anthropic | openai | openai-compatible | local | offline
    base_url: str = ""
    api_key: str = ""
    api_key_env: str = ""
    extra_headers: dict[str, str] = field(default_factory=dict)

    def resolve_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.api_key_env and os.environ.get(self.api_key_env):
            return os.environ[self.api_key_env]
        return ""


def _default_providers() -> dict[str, ProviderConfig]:
    return {
        "anthropic": ProviderConfig(
            kind="anthropic",
            base_url="https://api.anthropic.com",
            api_key_env="ANTHROPIC_API_KEY",
        ),
        "openai": ProviderConfig(
            kind="openai",
            base_url="https://api.openai.com/v1",
            api_key_env="OPENAI_API_KEY",
        ),
        "gemini": ProviderConfig(
            kind="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key_env="GEMINI_API_KEY",
        ),
        # A generic OpenAI-compatible endpoint: OpenRouter, Together, Groq,
        # vLLM, LM Studio, etc. The user supplies base_url + key.
        "compat": ProviderConfig(
            kind="openai-compatible",
            base_url="",
            api_key_env="ONYX_API_KEY",
        ),
        # A local server such as Ollama or LM Studio — no key needed.
        "local": ProviderConfig(
            kind="openai-compatible",
            base_url="http://localhost:11434/v1",
            api_key="ollama",
        ),
        # Deterministic, offline. Used for demos and tests; needs no network.
        "offline": ProviderConfig(kind="offline"),
    }


@dataclass
class Config:
    provider: str = "offline"
    model: str = "onyx-offline"
    mode: str = "ask"
    workspace: str = "."
    max_iterations: int = 50
    temperature: float = 0.0
    max_tokens: int = 4096
    stream: bool = True
    effort: str = "medium"
    auto_compact: bool = True
    context_budget: int = 24000
    theme: str = "onyx"
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    command_timeout: int = 120
    providers: dict[str, ProviderConfig] = field(default_factory=_default_providers)
    pricing: dict[str, tuple[float, float]] = field(default_factory=lambda: dict(DEFAULT_PRICING))
    mcp_servers: dict[str, dict[str, Any]] = field(default_factory=dict)
    config_path: str | None = None

    # Extended tools.
    web_enabled: bool = True          # web_search / fetch_url / browse
    web_allow_local: bool = False     # allow fetching localhost/private hosts
    media_enabled: bool = True        # draw_image / generate_image / speak / video_info
    discord_client_id: str = ""       # set to enable Discord Rich Presence

    # Security toolkit (ethical, authorised, scoped).
    security_enabled: bool = False
    scope_file: str = ""
    in_scope: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)

    # -- discovery ---------------------------------------------------------
    @staticmethod
    def discover_path() -> Path | None:
        env = os.environ.get("ONYX_CONFIG")
        if env:
            p = Path(env).expanduser()
            return p if p.is_file() else None
        local = Path.cwd() / "onyx.toml"
        if local.is_file():
            return local
        home = Path.home() / ".config" / "onyx" / "onyx.toml"
        if home.is_file():
            return home
        return None

    # -- loading -----------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path | None = None, overrides: dict[str, Any] | None = None) -> "Config":
        cfg = cls()
        chosen = Path(path).expanduser() if path else cls.discover_path()
        if chosen and Path(chosen).is_file():
            cfg._apply_file(Path(chosen))
            cfg.config_path = str(chosen)
        if overrides:
            cfg._apply_overrides(overrides)
        cfg._validate()
        return cfg

    def _apply_file(self, path: Path) -> None:
        with path.open("rb") as fh:
            data = tomllib.load(fh)

        for key in (
            "provider", "model", "mode", "workspace", "theme",
            "system_prompt", "effort",
        ):
            if key in data and isinstance(data[key], str):
                setattr(self, key, data[key])
        for key in ("max_iterations", "max_tokens", "command_timeout", "context_budget"):
            if key in data:
                setattr(self, key, int(data[key]))
        if "temperature" in data:
            self.temperature = float(data["temperature"])
        if "stream" in data:
            self.stream = bool(data["stream"])
        if "auto_compact" in data:
            self.auto_compact = bool(data["auto_compact"])

        for name, pdata in (data.get("providers") or {}).items():
            if not isinstance(pdata, dict):
                continue
            base = self.providers.get(name, ProviderConfig())
            self.providers[name] = ProviderConfig(
                kind=str(pdata.get("kind", base.kind)),
                base_url=str(pdata.get("base_url", base.base_url)),
                api_key=str(pdata.get("api_key", base.api_key)),
                api_key_env=str(pdata.get("api_key_env", base.api_key_env)),
                extra_headers={str(k): str(v) for k, v in (pdata.get("extra_headers") or {}).items()},
            )

        for model, pair in (data.get("pricing") or {}).items():
            try:
                self.pricing[model] = (float(pair[0]), float(pair[1]))
            except (TypeError, ValueError, IndexError):
                continue

        mcp = data.get("mcp_servers") or data.get("mcp") or {}
        if isinstance(mcp, dict):
            self.mcp_servers = {str(k): dict(v) for k, v in mcp.items() if isinstance(v, dict)}

        sec = data.get("security") or {}
        if isinstance(sec, dict):
            self.security_enabled = bool(sec.get("enabled", self.security_enabled))
            self.scope_file = str(sec.get("scope_file", self.scope_file))
            if "in_scope" in sec:
                self.in_scope = [str(x) for x in sec.get("in_scope", [])]
            if "out_of_scope" in sec:
                self.out_of_scope = [str(x) for x in sec.get("out_of_scope", [])]

        web = data.get("web") or {}
        if isinstance(web, dict):
            self.web_enabled = bool(web.get("enabled", self.web_enabled))
            self.web_allow_local = bool(web.get("allow_local", self.web_allow_local))

        media = data.get("media") or {}
        if isinstance(media, dict):
            self.media_enabled = bool(media.get("enabled", self.media_enabled))

        discord = data.get("discord") or {}
        if isinstance(discord, dict):
            self.discord_client_id = str(discord.get("client_id", self.discord_client_id))

    def _apply_overrides(self, overrides: dict[str, Any]) -> None:
        for key, value in overrides.items():
            if value is None:
                continue
            if key == "pricing" and isinstance(value, dict):
                self.pricing.update(value)
            elif hasattr(self, key):
                setattr(self, key, value)

    def _validate(self) -> None:
        if self.mode not in MODES:
            self.mode = "ask"
        if self.provider not in self.providers:
            # Allow an unknown provider name to fall back to offline rather
            # than crash; the UI will report it.
            self.providers.setdefault(self.provider, ProviderConfig(kind="offline"))
        self.max_iterations = max(1, int(self.max_iterations))
        self.command_timeout = max(1, int(self.command_timeout))
        self.effort = _normalise_effort(self.effort)
        self.workspace = str(Path(self.workspace).expanduser())

    # -- helpers -----------------------------------------------------------
    def provider_config(self) -> ProviderConfig:
        return self.providers[self.provider]

    def workspace_path(self) -> Path:
        return Path(self.workspace).expanduser().resolve()
