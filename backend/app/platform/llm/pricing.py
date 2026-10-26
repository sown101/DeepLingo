"""M2.3a: model prices and cost rules for the AI cost ledger (design section 5-7).

The same rules as the M2.2 benchmark harness, for runtime use: a cost is known only when the usage is complete and
consistent; anything else is `None`, which the ledger charges as the full reservation, never as zero. Output is billed
as total - prompt, which includes thinking whether or not it is reported apart.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass


def _finite_positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _count(usage: dict, key: str) -> int | None:
    value = usage.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens of one model under one versioned price list."""

    model: str
    input_usd_per_million: float
    output_usd_per_million: float
    price_version: str

    def __post_init__(self):
        if not self.model.strip() or not self.price_version.strip():
            raise ValueError("a model price needs a model and a price version")
        if not (_finite_positive(self.input_usd_per_million) and _finite_positive(self.output_usd_per_million)):
            raise ValueError("prices must be finite and positive")

    def cost(self, prompt_tokens: int, output_tokens: int) -> float:
        return (prompt_tokens * self.input_usd_per_million + output_tokens * self.output_usd_per_million) / 1_000_000

    def worst_case(self, max_input_tokens: int, max_output_tokens: int) -> float:
        if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in (max_input_tokens, max_output_tokens)):
            raise ValueError("token bounds must be positive integers")
        return self.cost(max_input_tokens, max_output_tokens)


@dataclass(frozen=True)
class MeasuredUsage:
    """Token counts of one response and its cost; `cost_usd` is None when the usage is incomplete."""

    prompt_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    cost_usd: float | None


def openai_compatible_usage(price: ModelPrice, usage: object) -> MeasuredUsage:
    """`usage` of an OpenAI-compatible response: prompt, completion and total tokens, all required."""
    if not isinstance(usage, dict):
        return MeasuredUsage(None, None, None, None)
    prompt, completion, total = (_count(usage, k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    if None in (prompt, completion, total) or total - prompt < completion:
        return MeasuredUsage(prompt, None, total, None)
    output = total - prompt
    return MeasuredUsage(prompt, output, total, price.cost(prompt, output))


def gemini_usage(price: ModelPrice, usage_metadata: object) -> MeasuredUsage:
    """`usageMetadata` of a native Gemini response; `thoughtsTokenCount` may be absent, never null."""
    if not isinstance(usage_metadata, dict):
        return MeasuredUsage(None, None, None, None)
    prompt, candidates, total = (_count(usage_metadata, k) for k in
                                 ("promptTokenCount", "candidatesTokenCount", "totalTokenCount"))
    thoughts = 0 if "thoughtsTokenCount" not in usage_metadata else _count(usage_metadata, "thoughtsTokenCount")
    if None in (prompt, candidates, total, thoughts) or total - prompt < candidates + thoughts:
        return MeasuredUsage(prompt, None, total, None)
    output = total - prompt
    return MeasuredUsage(prompt, output, total, price.cost(prompt, output))


@dataclass(frozen=True)
class ModelBound:
    """A priced model and the token bounds one request is reserved at (design section 7: a reservation, not a
    proven hard bound; a cost above it is a `bound_violation`)."""

    price: ModelPrice
    max_input_tokens: int
    max_output_tokens: int

    @property
    def reservation_usd(self) -> float:
        return self.price.worst_case(self.max_input_tokens, self.max_output_tokens)


def parse_price_table(raw: str) -> dict[str, ModelBound]:
    """`AI_COST_PRICES`: {"price_version": "...", "models": {"<model>": {"input_usd_per_million": .., "output_usd_per_million":
    .., "max_input_tokens": .., "max_output_tokens": ..}}}. Empty means no model is priced. Anything malformed raises."""
    if not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {"price_version", "models"} or not isinstance(data["models"], dict):
        raise ValueError("a price table has exactly price_version and models")
    version = data["price_version"]
    if not isinstance(version, str):
        raise ValueError("price_version must be a string")
    table = {}
    fields = {"input_usd_per_million", "output_usd_per_million", "max_input_tokens", "max_output_tokens"}
    for model, entry in data["models"].items():
        if not isinstance(entry, dict) or set(entry) != fields:
            raise ValueError(f"price of {model!r} must have exactly {sorted(fields)}")
        bound = ModelBound(ModelPrice(model, entry["input_usd_per_million"], entry["output_usd_per_million"], version),
                           entry["max_input_tokens"], entry["max_output_tokens"])
        if not 0 < bound.reservation_usd < 1000:  # the ledger refuses anything else
            raise ValueError(f"the reservation of {model!r} must be below 1000 USD")
        table[model] = bound
    return table
