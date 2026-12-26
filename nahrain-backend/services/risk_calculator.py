"""Multi-factor risk classification."""
from typing import Optional


def classify_risk(
    deficit_pct: float,
    quality: float,
    region: str,
    season: int,
    dam_fill: float,
) -> str:
    """Compute risk tier from environmental factors.

    Returns one of: "safe" | "warning" | "danger".
    """
    score = 0

    if deficit_pct > 30:
        score += 4
    elif deficit_pct > 15:
        score += 2
    elif deficit_pct > 5:
        score += 1

    if quality < 35:
        score += 2
    elif quality < 55:
        score += 1

    if season == 3 and region == "delta":
        score += 2
    elif season == 3 and region == "downstream":
        score += 1
    if dam_fill < 0.25:
        score += 1

    if score >= 5:
        return "danger"
    if score >= 2:
        return "warning"
    return "safe"


def estimate_days_to_risk(
    status: str, deficit_pct: float, vulnerability: float
) -> Optional[int]:
    """Estimate days until governorate reaches danger level.

    -1 sentinel encodes "no imminent risk"; None is used when status is already danger
    (effectively 0). The simulation result uses 0 for danger, -1 for safe.
    """
    if status == "danger":
        return 0
    if status == "safe":
        return -1
    base_days = 90
    days = base_days * (1 - deficit_pct / 50) * (1 - vulnerability * 0.3)
    return max(10, int(days))
