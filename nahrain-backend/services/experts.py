"""Expert authentication — full per-expert login.

Each expert has a username + password. Logging in rotates an opaque bearer
token stored on the expert row; callers send it as `Authorization: Bearer <token>`.
The point of this module is attribution: every captured expert insight should
carry the `expert_id` of the real person who shared it (see the orchestrator's
capture step + the `expert_knowledge.expert_id` column).

Passwords are hashed with PBKDF2-HMAC-SHA256 (stdlib only — no new dependency).
This is intentionally lightweight for a demo/competition; swap for the project's
eventual auth layer (JWT, refresh tokens, lockout, etc.) before production.
"""
import hashlib
import hmac
import logging
import secrets
from typing import Any, Optional

from fastapi import Header, HTTPException

from config import EXPERT_SEED, EXPERT_TOKEN_BYTES
from services.ai.store import ai_store

logger = logging.getLogger(__name__)

_PBKDF2_ROUNDS = 200_000


# ---- password hashing ----

def hash_password(password: str) -> str:
    """Return `pbkdf2$<rounds>$<salt_hex>$<hash_hex>`."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2${_PBKDF2_ROUNDS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds_s, salt_hex, hash_hex = stored.split("$")
        if scheme != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds_s)
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


# ---- seeding ----

def seed_default_experts() -> None:
    """Create the demo experts from EXPERT_SEED when the table is empty."""
    if ai_store.count_experts() > 0:
        return
    created = 0
    for tuple_str in EXPERT_SEED.split(","):
        parts = [p.strip() for p in tuple_str.split(":")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            continue
        username, password = parts[0], parts[1]
        name = parts[2] if len(parts) > 2 and parts[2] else username
        role = parts[3] if len(parts) > 3 and parts[3] else None
        if ai_store.get_expert_by_username(username):
            continue
        ai_store.create_expert(
            username=username,
            name=name,
            role=role,
            password_hash=hash_password(password),
        )
        created += 1
    if created:
        logger.info("Seeded %d default expert account(s)", created)


# ---- auth operations ----

def authenticate(username: str, password: str) -> Optional[dict[str, Any]]:
    """Verify credentials; on success rotate + persist a fresh token."""
    row = ai_store.get_expert_by_username(username)
    if not row or not verify_password(password, row["password_hash"]):
        return None
    token = secrets.token_urlsafe(EXPERT_TOKEN_BYTES)
    ai_store.set_expert_token(row["id"], token)
    return {**public_expert(row), "token": token}


def resolve_token(token: Optional[str]) -> Optional[dict[str, Any]]:
    if not token:
        return None
    row = ai_store.get_expert_by_token(token)
    return public_expert(row) if row else None


def public_expert(row: dict[str, Any]) -> dict[str, Any]:
    """Strip secrets before returning an expert to a client."""
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "role": row.get("role"),
    }


# ---- FastAPI dependencies ----

def _token_from_header(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip() or None


def optional_expert(
    authorization: Optional[str] = Header(default=None),
) -> Optional[dict[str, Any]]:
    """Resolve the bearer token if present; never raises. Anonymous => None."""
    return resolve_token(_token_from_header(authorization))


def current_expert(
    authorization: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Require a valid expert token; raises 401 otherwise."""
    expert = resolve_token(_token_from_header(authorization))
    if not expert:
        raise HTTPException(
            status_code=401,
            detail={"error": "Expert login required. Provide Authorization: Bearer <token>."},
        )
    return expert
