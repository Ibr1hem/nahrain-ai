"""Outbound notifications to n8n.

When a new PENDING expert-knowledge entry is captured, we POST a compact
payload to the configured n8n webhook so it can ping a human reviewer (Telegram)
with one-tap approve/reject. Fire-and-forget: failures are logged, never raised,
and never block the chat response.
"""
import logging
from typing import Any, Optional

import httpx

from config import (
    BACKEND_PUBLIC_URL,
    N8N_PENDING_WEBHOOK_URL,
    N8N_WEBHOOK_SECRET,
)
from services.ai.store import ai_store

logger = logging.getLogger(__name__)


def _expert_label(expert_id: Optional[str]) -> Optional[dict[str, Any]]:
    if not expert_id:
        return None
    row = ai_store.get_expert_by_id(expert_id)
    if not row:
        return {"id": expert_id, "name": expert_id}
    return {"id": row["id"], "name": row["name"], "role": row.get("role")}


async def notify_pending_capture(ek_id: str) -> None:
    """POST a captured pending entry to the n8n webhook. Safe to fire-and-forget."""
    if not N8N_PENDING_WEBHOOK_URL:
        return
    try:
        entry = ai_store.get_expert_knowledge(ek_id)
        if not entry:
            return
        backend = BACKEND_PUBLIC_URL.rstrip("/")
        payload = {
            "event": "expert_knowledge.pending",
            "id": entry["id"],
            "title": entry.get("title"),
            "content": entry.get("content"),
            "summary": entry.get("summary"),
            "tags": entry.get("tags"),
            "entities": {
                "governorate": entry.get("related_governorate"),
                "river": entry.get("related_river"),
                "dam": entry.get("related_dam"),
                "topic": entry.get("related_topic"),
            },
            "expert": _expert_label(entry.get("expert_id")),
            "created_at": entry.get("created_at"),
            # So n8n's HTTP node knows where to send the approve/reject callback.
            "approve_url": f"{backend}/api/ai/expert-knowledge/{entry['id']}/approve",
            "reject_url": f"{backend}/api/ai/expert-knowledge/{entry['id']}/reject",
            "secret": N8N_WEBHOOK_SECRET or None,
        }
        headers = {"Content-Type": "application/json"}
        if N8N_WEBHOOK_SECRET:
            headers["X-Webhook-Secret"] = N8N_WEBHOOK_SECRET
        async with httpx.AsyncClient(timeout=8.0) as client:
            await client.post(N8N_PENDING_WEBHOOK_URL, json=payload, headers=headers)
        logger.info("Notified n8n of pending expert knowledge %s", ek_id)
    except Exception as e:  # noqa: BLE001 — never let notification break chat
        logger.warning("n8n notify failed for %s: %s", ek_id, e)
