"""Expert authentication endpoints — login / whoami / (admin) list."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.ai.auth import require_admin
from services.ai.store import ai_store
from services.experts import authenticate, current_expert

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=200)


@router.post("/expert/login")
def login(req: LoginRequest) -> dict[str, Any]:
    result = authenticate(req.username, req.password)
    if not result:
        raise HTTPException(status_code=401, detail={"error": "Invalid username or password"})
    return {
        "token": result["token"],
        "expert": {k: v for k, v in result.items() if k != "token"},
    }


@router.get("/expert/me")
def me(expert: dict[str, Any] = Depends(current_expert)) -> dict[str, Any]:
    return {"expert": expert}


@router.get("/experts", dependencies=[Depends(require_admin)])
def list_experts() -> dict[str, Any]:
    return {"experts": ai_store.list_experts()}
