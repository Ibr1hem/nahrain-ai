"""Lightweight evaluation script for the AI orchestrator.

Runs a fixed benchmark set against the live orchestrator (real LLM calls) and
reports per-case pass/fail plus aggregate scores. A case passes when the
classified intent and the set of fired tools both match the expected values
(tools as a set; order does not matter).

Usage:
    python -m scripts.eval_ai
    python -m scripts.eval_ai --limit 4
    python -m scripts.eval_ai --json > results.json
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

# Make the project root importable when running this script directly.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


BENCHMARK: list[dict] = [
    {
        "q": "What is salinity?",
        "expected_intent": "general_question",
        "expected_tools_subset": [],
    },
    {
        "q": "Current status of Dhi Qar?",
        "expected_intent": "governorate_analysis",
        "expected_tools_subset": ["getGovernorateStatus"],
    },
    {
        "q": "How many days until Dhi Qar reaches danger?",
        "expected_intent": "risk_prediction",
        "expected_tools_subset": ["predictDaysToCritical"],
    },
    {
        "q": "What if Tigris inflow drops by 20%?",
        "expected_intent": "scenario_simulation",
        "expected_tools_subset": ["runInflowReductionScenario"],
    },
    {
        "q": "شنو وضع ذي قار؟",
        "expected_intent": "governorate_analysis",
        "expected_tools_subset": ["getGovernorateStatus"],
    },
    {
        "q": "إذا قلت واردات الفرات 25% شنو يصير على البصرة؟",
        "expected_intent": "scenario_simulation",
        "expected_tools_subset": ["runInflowReductionScenario"],
    },
    {
        "q": "Wasit and Diyala should be monitored early when Tigris flow drops.",
        "expected_intent": "expert_knowledge_capture",
        "expected_tools_subset": ["savePendingExpertKnowledge"],
    },
    {
        "q": "Give me a report about Basra water quality.",
        "expected_intent": "report_request",
        "expected_tools_subset": ["getWaterQuality"],
    },
]


def _set_env_from_example() -> None:
    """Load OPENROUTER_* from .env.example if no .env exists (matches our test pattern)."""
    import os
    env_file = ROOT / ".env"
    src = env_file if env_file.exists() else (ROOT / ".env.example")
    if not src.exists():
        return
    for line in src.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        if key.startswith("OPENROUTER_") and val and key not in os.environ:
            os.environ[key] = val


async def _run_one(case: dict, orch) -> dict:
    start = time.perf_counter()
    result = await orch.run(case["q"], persist=False)
    elapsed = round((time.perf_counter() - start) * 1000, 1)
    fired_tools = {tc["tool"] for tc in result["tool_calls"] if tc["status"] == "ok"}
    expected_tools = set(case.get("expected_tools_subset") or [])
    intent_ok = result["classification"]["intent"] == case["expected_intent"]
    tools_ok = expected_tools.issubset(fired_tools)
    return {
        "q": case["q"],
        "expected_intent": case["expected_intent"],
        "actual_intent": result["classification"]["intent"],
        "intent_ok": intent_ok,
        "expected_tools_subset": sorted(expected_tools),
        "fired_tools": sorted(fired_tools),
        "tools_ok": tools_ok,
        "pass": intent_ok and tools_ok,
        "latency_ms": elapsed,
        "answered_by_model": result.get("model"),
        "fallback_used": result.get("fallback_used", False),
        "classifier_source": result["classification"].get("source"),
        "classifier_confidence": result["classification"].get("confidence"),
    }


async def main(limit: int | None = None, as_json: bool = False) -> int:
    _set_env_from_example()
    from services.data_loader import data_loader
    from services.ml_predictor import ml_predictor
    from services.ai.registry.entities import entity_registry
    from services.ai.orchestrator import Orchestrator

    data_loader.load_all()
    ml_predictor.load()
    entity_registry.load()

    orch = Orchestrator()
    cases = BENCHMARK[:limit] if limit else BENCHMARK
    rows: list[dict] = []
    for i, case in enumerate(cases, 1):
        if not as_json:
            print(f"[{i}/{len(cases)}] {case['q']}", flush=True)
        rows.append(await _run_one(case, orch))

    passed = sum(1 for r in rows if r["pass"])
    summary = {
        "total": len(rows),
        "passed": passed,
        "failed": len(rows) - passed,
        "pass_rate": round(passed / len(rows), 3) if rows else 0,
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / len(rows), 1) if rows else 0,
        "fallback_used_count": sum(1 for r in rows if r["fallback_used"]),
    }

    payload = {"summary": summary, "results": rows}
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print()
        print(f"=== Summary ===")
        print(f"  passed: {summary['passed']}/{summary['total']}  pass_rate: {summary['pass_rate']}")
        print(f"  avg_latency_ms: {summary['avg_latency_ms']}  fallback_used: {summary['fallback_used_count']}")
        print()
        for r in rows:
            mark = "PASS" if r["pass"] else "FAIL"
            print(f"  {mark}  {r['q'][:60]:<60}  intent={r['actual_intent']}  tools={r['fired_tools']}")

    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N cases")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of human-readable output")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(limit=args.limit, as_json=args.json)))
