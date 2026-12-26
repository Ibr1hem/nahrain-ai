"""Placeholder admin auth for AI admin / registry endpoints.

The wider project does not yet have a full auth layer. This module provides a
minimal token-header dependency so the admin endpoints can be protected in
production without blocking local development.

Behavior:
  - If AI_REQUIRE_ADMIN_AUTH is false (default), the dependency is a no-op.
  - If AI_REQUIRE_ADMIN_AUTH is true and AI_ADMIN_TOKEN is empty, the
    dependency rejects every request (mis-configured, fail closed).
  - If AI_REQUIRE_ADMIN_AUTH is true and AI_ADMIN_TOKEN is set, the request
    must carry header `X-Admin-Token: <same value>` (constant-time compare).

TODO: replace with the project's eventual auth layer (user roles, JWT, etc.).
"""
import hmac
from typing import Optional

from fastapi import Header, HTTPException

from config import AI_ADMIN_TOKEN, AI_REQUIRE_ADMIN_AUTH


def require_admin(x_admin_token: Optional[str] = Header(default=None)) -> None:
    """FastAPI dependency. Raises 401 if admin auth is enabled and missing/wrong."""
    if not AI_REQUIRE_ADMIN_AUTH:
        return
    if not AI_ADMIN_TOKEN:
        # Misconfigured: enforcement on but no token set. Fail closed.
        raise HTTPException(
            status_code=503,
            detail={"error": "Admin auth required but AI_ADMIN_TOKEN is not configured."},
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, AI_ADMIN_TOKEN):
        raise HTTPException(
            status_code=401,
            detail={"error": "Admin auth required. Provide X-Admin-Token header."},
        )
