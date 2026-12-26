"""Telegram reviewer poller — applies Approve/Reject button taps.

Why polling: Telegram delivers button taps to whoever owns the bot's update
stream. Rather than expose n8n via a public webhook/tunnel (fragile on localhost
— DNS races, ephemeral URLs), the backend long-polls `getUpdates`. n8n still
SENDS the review card; this module applies the decision to the expert-knowledge
store and edits the card. No tunnel, no public URL, survives restarts.

getUpdates is mutually exclusive with a webhook, so we deleteWebhook on start.
"""
import asyncio
import logging
from typing import Any, Optional

import httpx

from config import TELEGRAM_BOT_TOKEN
from services.ai.store import ai_store

logger = logging.getLogger(__name__)
_API = "https://api.telegram.org"


class TelegramPoller:
    def __init__(self, token: str) -> None:
        self._token = token
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._offset: Optional[int] = None

    async def start(self) -> None:
        if not self._token:
            logger.info("Telegram reviewer poller disabled (no TELEGRAM_BOT_TOKEN)")
            return
        # Free the update stream from any leftover webhook so getUpdates works.
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                await c.get(f"{_API}/bot{self._token}/deleteWebhook",
                            params={"drop_pending_updates": "false"})
        except Exception as e:  # noqa: BLE001
            logger.warning("deleteWebhook failed (continuing): %s", e)
        self._stop.clear()
        self._task = asyncio.create_task(self._run())
        logger.info("✅ Telegram reviewer poller started (getUpdates long-poll)")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _run(self) -> None:
        # Long timeout so getUpdates blocks server-side instead of busy-looping.
        async with httpx.AsyncClient(timeout=40) as c:
            while not self._stop.is_set():
                try:
                    params: dict[str, Any] = {"timeout": 25, "allowed_updates": '["callback_query"]'}
                    if self._offset is not None:
                        params["offset"] = self._offset
                    r = await c.get(f"{_API}/bot{self._token}/getUpdates", params=params)
                    data = r.json()
                    if not data.get("ok"):
                        logger.warning("getUpdates not ok: %s", data.get("description"))
                        await asyncio.sleep(3)
                        continue
                    for upd in data.get("result", []):
                        self._offset = upd["update_id"] + 1
                        cq = upd.get("callback_query")
                        if cq:
                            await self._handle_callback(c, cq)
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001 — never let the loop die
                    logger.warning("poll iteration error: %s", e)
                    await asyncio.sleep(3)

    async def _handle_callback(self, c: httpx.AsyncClient, cq: dict[str, Any]) -> dict[str, Any]:
        """Apply one Approve/Reject tap. Returns a small result dict (for tests)."""
        data = cq.get("data") or ""
        if data.startswith("a:"):
            action, status = "approve", "approved"
        elif data.startswith("r:"):
            action, status = "reject", "rejected"
        else:
            return {"ok": False, "reason": "unknown callback_data"}
        ek_id = data.split(":", 1)[1].strip()

        frm = cq.get("from") or {}
        approver = "@" + (frm.get("username") or frm.get("first_name") or str(frm.get("id") or "reviewer"))

        row = ai_store.set_expert_knowledge_status(ek_id, status, approved_by=approver) if ek_id else None

        # Clear the button spinner.
        try:
            await c.post(f"{_API}/bot{self._token}/answerCallbackQuery", json={
                "callback_query_id": cq.get("id"),
                "text": ("✅ تم الاعتماد" if action == "approve" else "❌ تم الرفض") if row else "تعذّر التحديث (انتهت صلاحيته؟)",
            })
        except Exception:  # noqa: BLE001
            pass

        # Edit the card to show the outcome.
        msg = cq.get("message") or {}
        if row and msg.get("message_id") and (msg.get("chat") or {}).get("id") is not None:
            tag = "✅ APPROVED" if action == "approve" else "❌ REJECTED"
            new_text = (msg.get("text") or "").rstrip() + f"\n\n{tag} by {approver}"
            try:
                await c.post(f"{_API}/bot{self._token}/editMessageText", json={
                    "chat_id": msg["chat"]["id"],
                    "message_id": msg["message_id"],
                    "text": new_text,
                })
            except Exception:  # noqa: BLE001
                pass

        logger.info("review tap: %s %s by %s (applied=%s)", action, ek_id, approver, bool(row))
        return {"ok": bool(row), "action": action, "ek_id": ek_id, "approver": approver}


poller = TelegramPoller(TELEGRAM_BOT_TOKEN)
