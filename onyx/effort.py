"""Reasoning-effort control.

A single knob — ``low`` | ``medium`` | ``high`` | ``max`` — that Onyx maps to
the right per-provider request parameters:

* Anthropic: an extended-thinking budget (``thinking.budget_tokens``).
* OpenAI reasoning models (o-series, gpt-5*): ``reasoning_effort``.
* Everything else: a sensible ``max_tokens`` scaling.

Unknown levels fall back to ``medium``. A provider that does not understand a
parameter simply ignores it, so turning the knob is always safe.
"""

from __future__ import annotations

LEVELS = ("low", "medium", "high", "max")

# thinking-token budget per level (Anthropic extended thinking)
_THINKING_BUDGET = {"low": 0, "medium": 4000, "high": 12000, "max": 24000}
# OpenAI reasoning_effort mapping
_OPENAI_EFFORT = {"low": "low", "medium": "medium", "high": "high", "max": "high"}
# max_tokens multiplier for providers without a native effort knob
_TOKEN_SCALE = {"low": 0.5, "medium": 1.0, "high": 2.0, "max": 4.0}


def normalise(level: str) -> str:
    level = (level or "").strip().lower()
    return level if level in LEVELS else "medium"


def scaled_max_tokens(level: str, base_max_tokens: int) -> int:
    return max(256, int(base_max_tokens * _TOKEN_SCALE[normalise(level)]))


def anthropic_params(level: str) -> dict:
    budget = _THINKING_BUDGET[normalise(level)]
    if budget <= 0:
        return {}
    return {"thinking": {"type": "enabled", "budget_tokens": budget}}


def openai_params(level: str, model: str) -> dict:
    # Only reasoning-capable models accept reasoning_effort.
    m = (model or "").lower()
    if any(tag in m for tag in ("o1", "o3", "o4", "gpt-5", "reason")):
        return {"reasoning_effort": _OPENAI_EFFORT[normalise(level)]}
    return {}
