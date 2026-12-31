from __future__ import annotations

from onyx.effort import (
    anthropic_params,
    normalise,
    openai_params,
    scaled_max_tokens,
)


def test_normalise():
    assert normalise("HIGH") == "high"
    assert normalise("bogus") == "medium"
    assert normalise("") == "medium"


def test_scaled_max_tokens_increases_with_effort():
    assert scaled_max_tokens("low", 4000) < scaled_max_tokens("high", 4000)
    assert scaled_max_tokens("max", 4000) == 16000
    assert scaled_max_tokens("anything", 4000) == 4000  # medium default


def test_anthropic_thinking_budget():
    assert anthropic_params("low") == {}  # no thinking at low
    high = anthropic_params("high")
    assert high["thinking"]["type"] == "enabled"
    assert high["thinking"]["budget_tokens"] > 0


def test_openai_effort_only_for_reasoning_models():
    assert openai_params("high", "gpt-4o") == {}
    assert openai_params("high", "o4-mini") == {"reasoning_effort": "high"}
    assert openai_params("low", "gpt-5-mini") == {"reasoning_effort": "low"}
