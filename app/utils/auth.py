"""
Shared authentication, authorization, and redirect safety helpers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Optional, Set
from urllib.parse import urlparse

from fastapi import HTTPException, Request

from app import database
from app.config import settings
from app.utils.crypto import hash_api_key

ALL_API_SCOPES: Set[str] = {
    "scans:read",
    "scans:write",
    "watchlists:read",
    "watchlists:write",
    "alerts:read",
    "alerts:write",
}
SESSION_ONLY_SCOPES: Set[str] = {"developer:manage", "byok:manage"}


@dataclass
class AuthContext:
    user_id: str
    auth_method: Literal["jwt", "api_key", "guest"]
    scopes: Set[str]
    api_key_id: Optional[str] = None


def resolve_auth_context(
    request: Request,
    authorization: Optional[str] = None,
) -> AuthContext:
    """Resolve user identity and scopes from X-API-Key, Bearer token, or cookies."""
    raw_api_key = request.headers.get("x-api-key")
    auth_hdr = authorization or request.headers.get("authorization")
    if not raw_api_key and auth_hdr and auth_hdr.startswith("Bearer nxp_"):
        raw_api_key = auth_hdr.removeprefix("Bearer ").strip()

    if raw_api_key:
        rec = database.get_api_key_by_hash(hash_api_key(raw_api_key))
        if not rec or rec.get("revoked_at"):
            raise HTTPException(status_code=401, detail="Invalid or revoked API key.")
        exp = rec.get("expires_at")
        if exp and str(exp) <= datetime.now(timezone.utc).isoformat():
            raise HTTPException(status_code=401, detail="API key has expired.")
        database.touch_api_key_last_used(rec["id"])
        return AuthContext(
            user_id=str(rec["user_id"]),
            auth_method="api_key",
            scopes=set(rec.get("scopes") or []),
            api_key_id=rec["id"],
        )

    uid = extract_user_id(request, auth_hdr)
    if uid:
        return AuthContext(
            user_id=str(uid),
            auth_method="jwt",
            scopes=ALL_API_SCOPES | SESSION_ONLY_SCOPES,
        )
    return AuthContext(
        user_id="guest",
        auth_method="guest",
        scopes=ALL_API_SCOPES | SESSION_ONLY_SCOPES,
    )


def require_scope(scope: str):
    """FastAPI dependency enforcing a required permission scope."""
    async def _dep(request: Request) -> AuthContext:
        ctx = resolve_auth_context(request)
        if scope not in ctx.scopes:
            raise HTTPException(
                status_code=403,
                detail=f"Missing required scope: {scope}",
            )
        return ctx
    return _dep


def extract_user_id(request: Request, authorization: Optional[str] = None) -> Optional[str]:
    """
    Identify the current user from Authorization Bearer header or session cookies.
    Returns Supabase user ID (or email in dev/no-Supabase mode), or None for guests.
    """
    token: Optional[str] = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
    elif settings.has_supabase:
        token = request.cookies.get("access_token")

    if token and settings.has_supabase:
        try:
            client = database.get_supabase()
            if client:
                user = client.auth.get_user(token)
                return str(user.user.id) if user and user.user else None
        except Exception:
            return None

    if settings.has_supabase:
        return None
    return request.cookies.get("user_email")


def verify_search_access(
    record: Optional[dict],
    current_user_id: Optional[str],
) -> dict:
    """
    Enforce ownership on search records.
    - Missing record -> 404
    - Owned record (user_id is set) -> 401 if unauthenticated, 403 if wrong user
    - Guest record (user_id is None) -> accessible by search_id
    """
    if not record:
        raise HTTPException(status_code=404, detail="Search not found")

    owner_id = record.get("user_id")
    if owner_id is not None:
        if current_user_id is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        if current_user_id != owner_id:
            raise HTTPException(status_code=403, detail="Not authorized to access this search")

    return record


def get_safe_redirect(next_url: Optional[str], default: str = "/") -> str:
    """Allow only relative internal redirect paths to prevent open redirects."""
    if not next_url:
        return default
    candidate = next_url.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or candidate.startswith("/\\"):
        return default
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc:
        return default
    return candidate
