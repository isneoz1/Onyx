from __future__ import annotations

from onyx.usage import UsageTracker, price_for


def test_cost_accumulates():
    u = UsageTracker(pricing={"m": (10.0, 20.0)})
    delta = u.add("m", 1_000_000, 1_000_000)
    assert round(delta, 6) == 30.0
    assert u.input_tokens == 1_000_000
    assert u.output_tokens == 1_000_000
    assert round(u.cost, 6) == 30.0
    assert u.requests == 1


def test_by_model_breakdown():
    u = UsageTracker(pricing={"a": (1.0, 1.0), "b": (2.0, 2.0)})
    u.add("a", 1000, 0)
    u.add("b", 0, 1000)
    assert set(u.by_model) == {"a", "b"}


def test_price_prefix_match():
    pricing = {"gpt-4o": (2.5, 10.0)}
    assert price_for("gpt-4o-2024-08-06", pricing) == (2.5, 10.0)
    assert price_for("totally-unknown", pricing) == (0.0, 0.0)


def test_summary_is_readable():
    u = UsageTracker()
    u.add("local", 10, 20)
    assert "tokens" in u.summary()
