"""AI assistant endpoints — natural conversational chat backed by the orchestrator."""
import logging
from typing import Any, Literal, Optional

import json as _json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from services.ai.auth import require_admin
from services.ai.orchestrator import orchestrator, run_stream
from services.experts import optional_expert
from services.ai.prompts.classifier import build_classifier_system_prompt
from services.ai.provider.openrouter import openrouter_client
from services.ai.registry import (
    entities as entity_registry_mod,
    geography as geography_registry,
    intents as intent_registry,
    tools as tool_registry,
)
from services.ai.store import ai_store

from config import (
    OPENROUTER_CLASSIFIER_MODEL,
    OPENROUTER_FALLBACK_MODEL,
    OPENROUTER_MAIN_MODEL,
)

router = APIRouter()
logger = logging.getLogger(__name__)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    history: Optional[list[ChatMessage]] = None
    conversation_id: Optional[str] = None
    persist: bool = True
    debug: bool = False


class ChatResponse(BaseModel):
    answer: str
    conversation_id: Optional[str] = None
    model: Optional[str] = None
    fallback_used: bool = False
    latency_ms: float
    sources: list[dict[str, Any]] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
    debug: Optional[dict[str, Any]] = None


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, expert: Optional[dict] = Depends(optional_expert)):
    history_payload = [m.model_dump() for m in (req.history or [])]
    try:
        result = await orchestrator.run(
            req.message,
            history=history_payload,
            conversation_id=req.conversation_id,
            persist=req.persist,
            expert_id=expert["id"] if expert else None,
        )
    except Exception as e:
        logger.exception("Orchestrator crashed")
        raise HTTPException(
            status_code=500,
            detail={"error": "AI orchestrator failure", "details": str(e)},
        )

    response = ChatResponse(
        answer=result["answer"],
        conversation_id=result.get("conversation_id"),
        model=result.get("model"),
        fallback_used=result.get("fallback_used", False),
        latency_ms=result.get("latency_ms", 0.0),
        sources=result.get("sources") or [],
        meta=result.get("meta") or {},
    )
    if req.debug:
        classification = result["classification"]
        response.debug = {
            "classification": classification,
            "raw_classifier_output": classification.get("raw_llm_output"),
            "classification_warnings": classification.get("warnings", []),
            "unresolved_entities": classification.get("unresolved_entities", {}),
            "tool_calls": result["tool_calls"],
            "rejected_tools": result.get("rejected_tools", []),
            "tool_results": result["tool_results"],
        }
    return response


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest, expert: Optional[dict] = Depends(optional_expert)):
    """SSE-streamed chat. Emits meta -> delta* -> done (or error)."""
    history_payload = [m.model_dump() for m in (req.history or [])]
    expert_id = expert["id"] if expert else None

    async def event_stream():
        try:
            async for evt in run_stream(
                req.message,
                history=history_payload,
                conversation_id=req.conversation_id,
                persist=req.persist,
                expert_id=expert_id,
            ):
                et = evt.pop("type", "message")
                yield f"event: {et}\ndata: {_json.dumps(evt, ensure_ascii=False, default=str)}\n\n"
        except Exception as e:
            logger.exception("chat/stream crashed")
            yield f"event: error\ndata: {_json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",  # disable reverse-proxy buffering
            "Connection": "keep-alive",
        },
    )


@router.get("/conversations")
def list_conversations(limit: int = 50):
    return {"conversations": ai_store.list_conversations(limit=limit)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    conv = ai_store.get_conversation(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail={"error": "Conversation not found"})
    messages = ai_store.get_history(conversation_id, limit=200)
    return {"conversation": conv, "messages": messages}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str):
    if not ai_store.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail={"error": "Conversation not found"})
    return {"deleted": True}


@router.get("/health")
def ai_health():
    return {
        "status": "ok",
        "openrouter_configured": openrouter_client.is_configured,
        "main_model": OPENROUTER_MAIN_MODEL,
        "fallback_model": OPENROUTER_FALLBACK_MODEL,
        "classifier_model": OPENROUTER_CLASSIFIER_MODEL or OPENROUTER_MAIN_MODEL,
    }


class ExpertKnowledgeApprovalRequest(BaseModel):
    approver: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = Field(None, max_length=500)


@router.get("/expert-knowledge", dependencies=[Depends(require_admin)])
def list_expert_knowledge_entries(
    status: Optional[Literal["pending", "approved", "rejected"]] = Query(None),
    limit: int = Query(100, ge=1, le=500),
):
    return {
        "count_by_status": {
            "pending": len(ai_store.list_expert_knowledge(status="pending", limit=10_000)),
            "approved": len(ai_store.list_expert_knowledge(status="approved", limit=10_000)),
            "rejected": len(ai_store.list_expert_knowledge(status="rejected", limit=10_000)),
        },
        "entries": ai_store.list_expert_knowledge(status=status, limit=limit),
    }


@router.get("/expert-knowledge/pending", dependencies=[Depends(require_admin)])
def list_pending_entries(limit: int = Query(100, ge=1, le=500)):
    return {"pending": ai_store.list_pending_expert_knowledge(limit=limit)}


@router.get("/expert-knowledge/{ek_id}", dependencies=[Depends(require_admin)])
def get_expert_knowledge(ek_id: str):
    row = ai_store.get_expert_knowledge(ek_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"error": "Expert knowledge entry not found"})
    return row


@router.post("/expert-knowledge/{ek_id}/approve", dependencies=[Depends(require_admin)])
def approve_expert_knowledge(ek_id: str, body: ExpertKnowledgeApprovalRequest):
    row = ai_store.set_expert_knowledge_status(ek_id, "approved", approved_by=body.approver)
    if row is None:
        raise HTTPException(status_code=404, detail={"error": "Expert knowledge entry not found"})
    return {"ok": True, **row}


@router.post("/expert-knowledge/{ek_id}/reject", dependencies=[Depends(require_admin)])
def reject_expert_knowledge(ek_id: str, body: ExpertKnowledgeApprovalRequest):
    row = ai_store.set_expert_knowledge_status(ek_id, "rejected", approved_by=body.approver)
    if row is None:
        raise HTTPException(status_code=404, detail={"error": "Expert knowledge entry not found"})
    return {"ok": True, **row}


@router.post("/voice/transcribe")
async def transcribe_voice(
    audio: UploadFile = File(...),
    language: Optional[str] = Form(None),
    prompt: Optional[str] = Form(None),
):
    """Transcribe an audio upload to text via the configured ASR provider.

    Mobile flow: record audio in ExpertScreen, POST it here, then POST the
    returned text to /api/ai/chat. Two round-trips, but keeps audio bytes off
    the chat endpoint.
    """
    from services.ai.voice import (
        TranscriptionError,
        TranscriptionUnavailable,
        is_configured,
        transcribe_audio,
    )

    if not is_configured():
        raise HTTPException(
            status_code=503,
            detail={
                "error": "ASR provider is not configured.",
                "configure": "Set AI_ASR_PROVIDER_API_KEY (and optionally AI_ASR_MODEL / AI_ASR_PROVIDER_BASE_URL) on the backend.",
            },
        )
    try:
        audio_bytes = await audio.read()
        result = await transcribe_audio(
            audio_bytes,
            filename=audio.filename or "audio.webm",
            content_type=audio.content_type or "audio/webm",
            language=language,
            prompt=prompt,
        )
    except TranscriptionUnavailable as e:
        raise HTTPException(status_code=503, detail={"error": str(e)})
    except TranscriptionError as e:
        raise HTTPException(status_code=502, detail={"error": str(e)})
    return result


@router.get("/voice/health")
def voice_health():
    """Public read-only check: is ASR configured? Doesn't leak the key."""
    from services.ai.voice import is_configured
    from config import AI_ASR_MODEL, AI_ASR_PROVIDER_BASE_URL

    return {
        "configured": is_configured(),
        "model": AI_ASR_MODEL if is_configured() else None,
        "base_url": AI_ASR_PROVIDER_BASE_URL if is_configured() else None,
    }


class ReportRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    governorate: Optional[str] = Field(None, max_length=80)
    river: Optional[str] = Field(None, max_length=80)
    scenario_id: Optional[str] = Field(None, max_length=80)
    language_hint: Optional[str] = Field(None, max_length=16)
    debug: bool = False


@router.post("/reports/generate")
async def generate_report_endpoint(req: ReportRequest):
    """Generate a structured Nahrain AI report as typed JSON (not freeform prose)."""
    from services.ai.reports import generate_report

    try:
        result = await generate_report(
            req.topic,
            governorate=req.governorate,
            river=req.river,
            scenario_id=req.scenario_id,
            language_hint=req.language_hint,
            debug=req.debug,
        )
    except Exception as e:
        logger.exception("Report generation failed")
        raise HTTPException(
            status_code=500,
            detail={"error": "Report generation failure", "details": str(e)},
        )
    return result


class ModelCompareRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    models: list[str] = Field(..., min_length=1, max_length=6)
    temperature: float = Field(0.4, ge=0.0, le=2.0)
    max_tokens: int = Field(800, ge=64, le=4000)
    system_prompt: Optional[str] = None


@router.post("/compare-models", dependencies=[Depends(require_admin)])
async def compare_models_endpoint(req: ModelCompareRequest):
    """Run the same prompt against several OpenRouter models in parallel. Admin-only (eval tool)."""
    from services.ai.compare import compare_models

    try:
        return await compare_models(
            req.message,
            req.models,
            system_prompt=req.system_prompt,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail={"error": str(e)})
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": str(e)})


@router.get("/analytics/summary", dependencies=[Depends(require_admin)])
def analytics_summary(window_hours: Optional[float] = Query(None, ge=0.0, le=24 * 365)):
    """Aggregate AI usage stats: intent distribution, fallback rate, latency percentiles."""
    import time as _t
    since = _t.time() - window_hours * 3600 if window_hours else None
    return ai_store.metrics_summary(since=since)


@router.get("/analytics/recent", dependencies=[Depends(require_admin)])
def analytics_recent(limit: int = Query(50, ge=1, le=500)):
    return {"rows": ai_store.metrics_recent(limit=limit)}


@router.get("/registry", dependencies=[Depends(require_admin)])
def registry_snapshot(include_prompt: bool = False):
    """Inspect what the classifier sees. Use for debugging registry edits."""
    entity_registry_mod.entity_registry.load()
    payload: dict[str, Any] = {
        "intents": intent_registry.list_intents(),
        "tools": tool_registry.summary_for_prompt(),
        "tool_categories": tool_registry.categories(),
        "entities": entity_registry_mod.entity_registry.summary_for_prompt(),
        "geography": geography_registry.snapshot(),
    }
    if include_prompt:
        payload["classifier_system_prompt"] = build_classifier_system_prompt()
    return payload
