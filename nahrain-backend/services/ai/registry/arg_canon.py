"""Canonicalize tool-call arguments so structurally-equal calls dedup.

The LLM and the planner often produce semantically-identical tool calls with
cosmetically-different args (sign flips, string-vs-number, gov-name vs gov-id).
This module normalizes both representations into the same canonical form,
which the orchestrator hashes for dedup.
"""
import hashlib
import json
import re
from typing import Any, Optional

from .normalizer import normalize


# Args whose semantic intent is a reduction/decrease — sign of input is irrelevant,
# the tool handler always converts to the canonical sign. Treat as |x|.
_ABS_ARGS: dict[str, set[str]] = {
    "runInflowReductionScenario": {"reduction_percent", "iran_reduction_percent"},
    "runConsumptionIncreaseScenario": {"demand_change_percent"},
}

# Args whose semantic intent is a negative change (drop/deterioration). Tool
# handler stores them as -|x|. Treat as -|x| for the canonical key too.
_NEG_ABS_ARGS: dict[str, set[str]] = {
    "runRainfallDecreaseScenario": {"rainfall_change_percent"},
    "runWaterQualityDeteriorationScenario": {"quality_change"},
}

# Arg names whose value is an entity reference. Per tool we know which type to
# normalize against (governorate / river / dam). Unknown types are skipped.
_ENTITY_ARG_TYPE: dict[str, str] = {
    "governorate_name": "governorate",
    "river_name": "river",
    "dam_name": "dam",
    "region": "governorate",
    "location": "governorate",
    "entity": "governorate",
    "river": "river",
    "governorate": "governorate",
    "dam": "dam",
}

# Numeric precision for floats — anything finer collapses into the same call.
_FLOAT_PRECISION = 3


def canonicalize_args(tool: str, args: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Return a stable canonical form of args for `tool`.

    Rules applied:
      - Numeric strings -> numbers
      - Floats rounded to _FLOAT_PRECISION decimals
      - Entity refs normalized to canonical ids via the registry
      - Sign normalization for reduction/deterioration args
      - Keys preserved (orchestrator sorts them when hashing)
    """
    if not args:
        return {}
    out: dict[str, Any] = {}
    abs_args = _ABS_ARGS.get(tool, set())
    neg_args = _NEG_ABS_ARGS.get(tool, set())

    for key, value in args.items():
        # Recursive dict / list normalization.
        if isinstance(value, dict):
            out[key] = canonicalize_args(tool, value)
            continue
        if isinstance(value, list):
            out[key] = [
                _canon_scalar(tool, key, v, abs_args, neg_args)
                for v in value
            ]
            continue
        out[key] = _canon_scalar(tool, key, value, abs_args, neg_args)
    return out


def canonical_key(tool: str, args: Optional[dict[str, Any]]) -> str:
    """Stable string key suitable for dedup. Sorted JSON of canonicalized args."""
    canon = canonicalize_args(tool, args)
    blob = json.dumps(canon, sort_keys=True, default=str, ensure_ascii=False)
    digest = hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]
    return f"{tool}:{digest}"


def _canon_scalar(
    tool: str,
    key: str,
    value: Any,
    abs_args: set[str],
    neg_args: set[str],
) -> Any:
    # Coerce string numbers (e.g. "20" -> 20.0).
    if isinstance(value, str) and _NUMERIC_STR.match(value.strip()):
        try:
            num = float(value)
            value = int(num) if num.is_integer() else num
        except ValueError:
            pass

    # Sign normalization for known reduction/deterioration args.
    if isinstance(value, (int, float)):
        if key in abs_args:
            value = abs(value)
        elif key in neg_args:
            value = -abs(value)
        # Round floats to a safe precision so 19.9999 == 20.
        if isinstance(value, float):
            value = round(value, _FLOAT_PRECISION)
            if value == int(value):
                value = int(value)
        return value

    # Entity normalization for known entity-bearing keys.
    if isinstance(value, str) and key in _ENTITY_ARG_TYPE:
        type_ = _ENTITY_ARG_TYPE[key]
        n = normalize(value, type_=type_)
        if n["found"]:
            return n["normalized"]
        return value.strip()

    if isinstance(value, str):
        return value.strip()
    return value


_NUMERIC_STR = re.compile(r"^-?\d+(\.\d+)?$")
