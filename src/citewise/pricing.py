"""Token pricing (USD per million tokens) used to estimate the cost of a run.

Prices change: check the provider's pricing page and update this table.
Cache reads/writes are priced as multiples of the input price unless listed.
"""

from __future__ import annotations

from dataclasses import dataclass

from citewise.types import Usage


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float | None = None  # defaults to 0.1x input
    cache_write: float | None = None  # defaults to 1.25x input (5-minute cache)


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.00, 20.00, cache_read=0.20),
    "claude-sonnet-5-5": Price(2.00, 10.00, cache_read=0.10),
    "claude-haiku-5-5": Price(0.10, 0.50),
    "claude-opus-4-8": Price(5.00, 25.00),
    "fake": Price(0.0, 0.0),
}


def cost_usd(model: str, usage: Usage) -> float | None:
    """Estimated cost of `usage` on `model`, or None if the model is not in the table."""
    price = PRICES.get(model)
    if price is None:
        return None
    cache_read = price.cache_read if price.cache_read is not None else price.input * 0.1
    cache_write = price.cache_write if price.cache_write is not None else price.input * 1.25
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * cache_read
        + usage.cache_write_tokens * cache_write
    )
    return total / 1_000_000
