"""Token cost from response usage and pricing.yaml (USD per million tokens)."""
from functools import lru_cache
from pathlib import Path

import yaml

PRICING_FILE = Path(__file__).resolve().parent.parent / "pricing.yaml"


@lru_cache
def load_pricing(path: Path = PRICING_FILE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def cost_usd(model: str, input_tokens: int, output_tokens: int, pricing: dict | None = None) -> float:
    """Dollar cost of one call; 0.0 for a model that has no price in pricing.yaml."""
    prices = (load_pricing() if pricing is None else pricing).get(model)
    if not prices:
        return 0.0
    return (input_tokens * prices["input"] + output_tokens * prices["output"]) / 1_000_000
