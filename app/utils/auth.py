"""
Shared authentication, authorization, and redirect safety helpers.
"""
from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException, Request

from app import database
from app.config import settings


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
