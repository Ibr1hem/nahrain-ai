"""Expert chatbot endpoints — conversational, with learning."""
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.expert.conversation import session_store
from services.expert.feedback import feedback_store, signature_for
from services.expert.intents import classify, resolve_active_subject
from services.expert.retrieval import retrieve_for
from services.expert.generator import generate


router = APIRouter()


class AskRequest(BaseModel):
    session_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=400)
    author: Optional[str] = None


class RatingRequest(BaseModel):
    session_id: str
    turn_id: str
    value: str = Field(..., pattern="^(up|down)$")
    author: Optional[str] = None


class CorrectionRequest(BaseModel):
    session_id: str
    turn_id: Optional[str] = None
    correction: str = Field(..., min_length=2, max_length=400)
    author: Optional[str] = None


@router.post("/ask")
async def ask(req: AskRequest):
    session = session_store.get_or_create(req.session_id)

    classification = classify(req.message)
    classification = resolve_active_subject(classification, session)
    intent = classification["intent"]
    entities = classification.get("entities") or {}
    topics = classification.get("topics") or []

    facts = await retrieve_for(intent, entities, topics)
    corrections = feedback_store.corrections_for(intent, entities)

    response = generate(intent, entities, facts, topics, corrections=corrections)
    response["intent"] = intent
    response["entities"] = entities

    turn = session_store.append_turn(
        session_id=session["id"],
        user_text=req.message,
        intent=intent,
        entities=entities,
        response=response,
    )
    response["turn_id"] = turn.get("id")
    response["session_id"] = session["id"]
    response["live"] = True

    return response


@router.post("/feedback/rate")
def rate(req: RatingRequest):
    if not session_store.get(req.session_id):
        raise HTTPException(status_code=404, detail={"error": "Session not found"})
    entry = feedback_store.add_rating(req.turn_id, req.value, author=req.author)
    return {"ok": True, "id": entry["id"]}


@router.post("/feedback/correction")
def correct(req: CorrectionRequest):
    session = session_store.get(req.session_id)
    if not session:
        raise HTTPException(status_code=404, detail={"error": "Session not found"})

    # Find the targeted turn (or pick the latest expert turn).
    target_turn = None
    if req.turn_id:
        target_turn = next((t for t in session["turns"] if t["id"] == req.turn_id), None)
    if target_turn is None and session["turns"]:
        target_turn = session["turns"][-1]
    if target_turn is None:
        raise HTTPException(status_code=400, detail={"error": "No turn to correct"})

    sig = signature_for(target_turn["intent"], target_turn["entities"])
    entry = feedback_store.add_correction(
        turn_id=target_turn["id"],
        signature=sig,
        correction=req.correction,
        author=req.author,
    )
    return {"ok": True, "id": entry["id"], "signature": sig}


@router.get("/sessions")
def list_sessions():
    items = session_store.list()
    # Trim payload: only return the head of each session for the index view.
    return {
        "count": len(items),
        "sessions": [
            {
                "id": s["id"],
                "created_at": s["created_at"],
                "updated_at": s["updated_at"],
                "turn_count": len(s["turns"]),
                "active_entity": s.get("active_entity"),
                "preview": (
                    s["turns"][-1]["user_text"][:80]
                    if s["turns"]
                    else ""
                ),
            }
            for s in items
        ],
    }


@router.get("/sessions/{session_id}")
def get_session(session_id: str):
    s = session_store.get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail={"error": "Session not found"})
    return s


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    if not session_store.delete(session_id):
        raise HTTPException(status_code=404, detail={"error": "Session not found"})
    return {"deleted": True}


@router.get("/corrections")
def list_corrections():
    items = feedback_store.list_corrections()
    return {"count": len(items), "corrections": items}


@router.delete("/corrections/{correction_id}")
def delete_correction(correction_id: str):
    if not feedback_store.delete_correction(correction_id):
        raise HTTPException(status_code=404, detail={"error": "Correction not found"})
    return {"deleted": True}
