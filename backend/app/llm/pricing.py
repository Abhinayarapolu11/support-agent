"""Cost estimates for the observability drawer."""
from __future__ import annotations

from dataclasses import dataclass

from app.llm.base import LLMUsage


@dataclass
class ModelPrice:
    input_per_m: float
    output_per_m: float
    free_tier: bool


def estimate_cost(usage: LLMUsage, price: ModelPrice) -> tuple[float, float]:
    """Return (estimated cost at reference prices, actual cost). Actual is 0 on a free tier."""
    estimated = (usage.input_tokens * price.input_per_m + usage.output_tokens * price.output_per_m) / 1_000_000
    actual = 0.0 if price.free_tier else estimated
    return estimated, actual
