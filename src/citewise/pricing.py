"""Token pricing (USD per million tokens) used to estimate the cost of a run.

Prices change. These were checked on PRICES_CHECKED against each provider's published
standard (non-batch) rates; update the table or override it without code changes:

    CITEWISE_PRICES=prices.json   # {"model-name": {"input": 0.3, "output": 2.5}, ...}

Gemini free-tier usage costs nothing; citewise still reports what the same run would
cost on the paid tier, which is the number that matters when choosing a model.
Local models (provider "ollama") cost nothing per token.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from citewise.types import Usage

PRICES_CHECKED = "2026-12-11"


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float | None = None  # defaults to 0.1x input
    cache_write: float | None = None  # defaults to 1.25x input (5-minute cache)


PRICES: dict[str, Price] = {
    # Anthropic
    "claude-opus-5-5": Price(4.00, 20.00, cache_read=0.20),
    "claude-sonnet-5-5": Price(2.00, 10.00, cache_read=0.10),
    "claude-haiku-5-5": Price(0.10, 0.50),
    "claude-opus-4-8": Price(5.00, 25.00),
    # Google Gemini (paid tier; text input up to 200k tokens)
    "gemini-3.5-flash-lite": Price(0.30, 2.50, cache_read=0.03),
    "gemini-3.5-flash": Price(1.50, 9.00, cache_read=0.15),
    "gemini-3.1-flash-lite": Price(0.25, 1.50, cache_read=0.025),
    # OpenAI
    "gpt-5.4-mini": Price(0.75, 4.50),
    "gpt-5.4-nano": Price(0.20, 1.25),
    "gpt-5-mini": Price(0.25, 2.00),
    "gpt-5-nano": Price(0.05, 0.40),
    # Local and test
    "ollama/": Price(0.0, 0.0),
    "fake": Price(0.0, 0.0),
}


@lru_cache(maxsize=4)
def _overrides(path: str | None) -> dict[str, Price]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {model: Price(**p) for model, p in data.items()}


def find_price(model: str) -> Price | None:
    """Exact match first, then the longest table key the model name starts with.

    Providers often report dated or suffixed names ("gemini-3.1-flash-lite-001"), and
    local models are tagged "ollama/<name>".
    """
    table = {**PRICES, **_overrides(os.environ.get("CITEWISE_PRICES"))}
    if model in table:
        return table[model]
    prefixes = [k for k in table if model.startswith(k)]
    return table[max(prefixes, key=len)] if prefixes else None


def cost_usd(model: str, usage: Usage) -> float | None:
    """Estimated cost of `usage` on `model`, or None if the model is not in the table."""
    price = find_price(model)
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
