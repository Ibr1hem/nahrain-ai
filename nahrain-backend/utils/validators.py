"""Input validation helpers."""
from typing import Any


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_pct(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator * 100


def is_valid_gov_id(gov_id: Any, allowed: set[str]) -> bool:
    return isinstance(gov_id, str) and gov_id in allowed
