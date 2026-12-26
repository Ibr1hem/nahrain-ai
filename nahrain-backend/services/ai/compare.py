"""Side-by-side model comparison — run the same prompt against multiple OpenRouter models."""
import asyncio
import logging
from typing import Any, Optional

from .prompts.system import SYSTEM_PROMPT
from .provider.openrouter import OpenRouterClient, OpenRouterError, openrouter_client

logger = logging.getLogger(__name__)


async def compare_models(
    message: str,
    models: list[str],
    *,
    system_prompt: Optional[str] = None,
    temperature: float = 0.4,
    max_tokens: int = 800,
    client: Optional[OpenRouterClient] = None,
) -> dict[str, Any]:
    """Call each model in parallel. Returns per-model {answer | error, latency_ms, fallback_used}."""
    if not models:
        raise ValueError("At least one model is required")
    used_client = client or openrouter_client
    if not used_client.is_configured:
        raise RuntimeError("OpenRouter is not configured")

    messages = [
        {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]

    async def call(model: str) -> dict[str, Any]:
        try:
            result = await used_client.chat(
                messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return {
                "model": model,
                "ok": True,
                "answer": result.get("content"),
                "answered_by_model": result.get("model"),
                "latency_ms": result.get("latency_ms"),
                "fallback_used": result.get("fallback_used", False),
                "usage": result.get("usage", {}),
            }
        except OpenRouterError as e:
            return {"model": model, "ok": False, "error": str(e)}
        except Exception as e:
            logger.exception("Comparison call to %s crashed", model)
            return {"model": model, "ok": False, "error": f"{type(e).__name__}: {e}"}

    results = await asyncio.gather(*(call(m) for m in models))
    successful = [r for r in results if r.get("ok")]
    if successful:
        fastest = min(successful, key=lambda r: r.get("latency_ms") or float("inf"))
        slowest = max(successful, key=lambda r: r.get("latency_ms") or 0)
        ranking = {
            "fastest": fastest.get("model"),
            "slowest": slowest.get("model"),
            "success_count": len(successful),
            "failure_count": len(results) - len(successful),
        }
    else:
        ranking = {"fastest": None, "slowest": None, "success_count": 0, "failure_count": len(results)}

    return {"results": results, "ranking": ranking}
