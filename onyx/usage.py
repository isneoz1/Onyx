"""Token and cost accounting.

Prices are rough, user-editable estimates expressed in USD per **million**
tokens. They are only ever used to show an approximate running cost; nothing in
Onyx depends on them being exact. Override them in ``onyx.toml`` under
``[pricing]``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# USD per 1,000,000 tokens: (input, output). Estimates — override in config.
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    "claude-opus-4-8": (15.0, 75.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-haiku-4-5": (1.0, 5.0),
    "gpt-4o": (2.5, 10.0),
    "gpt-4o-mini": (0.15, 0.6),
    "o4-mini": (1.1, 4.4),
    # Local models cost nothing to run.
    "local": (0.0, 0.0),
}


def price_for(model: str, pricing: dict[str, tuple[float, float]]) -> tuple[float, float]:
    """Best-effort price lookup with prefix matching."""
    if model in pricing:
        return pricing[model]
    for key, value in pricing.items():
        if model.startswith(key) or key in model:
            return value
    return (0.0, 0.0)


@dataclass
class UsageTracker:
    """Accumulates tokens and an estimated dollar cost across a session."""

    pricing: dict[str, tuple[float, float]] = field(default_factory=lambda: dict(DEFAULT_PRICING))
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    requests: int = 0
    by_model: dict[str, dict[str, float]] = field(default_factory=dict)

    def add(self, model: str, input_tokens: int = 0, output_tokens: int = 0) -> float:
        """Record a request; return the incremental cost in USD."""
        input_tokens = max(0, int(input_tokens or 0))
        output_tokens = max(0, int(output_tokens or 0))
        in_price, out_price = price_for(model, self.pricing)
        delta = (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price

        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cost += delta
        self.requests += 1

        slot = self.by_model.setdefault(
            model, {"input_tokens": 0, "output_tokens": 0, "cost": 0.0, "requests": 0}
        )
        slot["input_tokens"] += input_tokens
        slot["output_tokens"] += output_tokens
        slot["cost"] += delta
        slot["requests"] += 1
        return delta

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def summary(self) -> str:
        return (
            f"{self.requests} request(s) · "
            f"{self.input_tokens:,} in / {self.output_tokens:,} out "
            f"({self.total_tokens:,} tokens) · ~${self.cost:.4f}"
        )

    def to_dict(self) -> dict:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost": self.cost,
            "requests": self.requests,
            "by_model": self.by_model,
        }
