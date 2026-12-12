"""
Request-Scoped BYOK Provider Key Resolver & Live Key Verifier (Phase D).
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Dict, Optional, Tuple

import httpx

from app import database
from app.config import settings
from app.utils.crypto import VaultDecryptionError, build_byok_aad, decrypt_secret

_byok_keys_var: ContextVar[Dict[str, str]] = ContextVar("nexus_byok_keys", default={})

ALL_BYOK_PROVIDERS = (
    "github", "hunter", "apollo", "pdl", "serpapi",
    "openai", "anthropic", "openrouter",
)


def _env_fallback(provider: str) -> Optional[str]:
    if provider == "github":
        return settings.github_auth_token
    if provider == "hunter":
        return settings.hunter_api_key
    if provider == "apollo":
        return settings.apollo_api_key
    if provider == "pdl":
        return settings.pdl_api_key
    if provider == "serpapi":
        return settings.serpapi_api_key
    if provider == "openai":
        return settings.openai_api_key
    if provider == "anthropic":
        return settings.anthropic_api_key
    if provider == "openrouter":
        return settings.openrouter_api_key
    return None


@asynccontextmanager
async def use_user_providers(user_id: Optional[str]):
    """Load and decrypt active BYOK keys for `user_id` into ContextVar scope."""
    uid = database._effective_uid(user_id)
    decrypted: Dict[str, str] = {}
    for row in database.list_user_provider_keys(uid):
        if not row.get("is_active", True):
            continue
        prov = row.get("provider")
        enc = row.get("encrypted_key")
        if prov and enc:
            try:
                decrypted[prov] = decrypt_secret(enc, aad=build_byok_aad(uid, prov))
            except VaultDecryptionError:
                continue

    token = _byok_keys_var.set(decrypted)
    try:
        yield decrypted
    finally:
        _byok_keys_var.reset(token)


def get_provider_key(provider: str) -> Optional[str]:
    """Return BYOK key for current context, falling back to server env."""
    ctx_map = _byok_keys_var.get()
    if provider in ctx_map and ctx_map[provider]:
        return ctx_map[provider]
    return _env_fallback(provider)


def _scrub(text: str, raw_key: str) -> str:
    if not text or not raw_key:
        return text
    return text.replace(raw_key, "***")


async def verify_provider_key(provider: str, raw_key: str) -> Tuple[bool, str]:
    """Perform a lightweight read-only verification against the provider API."""
    key = raw_key.strip()
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            if provider == "github":
                resp = await client.get(
                    "https://api.github.com/user",
                    headers={"Authorization": f"Bearer {key}", "User-Agent": "NexusProbe"},
                )
            elif provider == "hunter":
                resp = await client.get("https://api.hunter.io/v2/account", params={"api_key": key})
            elif provider == "apollo":
                resp = await client.get(
                    "https://api.apollo.io/v1/auth/health",
                    headers={"X-Api-Key": key},
                )
            elif provider == "pdl":
                resp = await client.get(
                    "https://api.peopledatalabs.com/v5/company/enrich",
                    params={"website": "example.com"},
                    headers={"X-Api-Key": key},
                )
                if resp.status_code in (200, 404):
                    return True, "Key verified."
            elif provider == "serpapi":
                resp = await client.get("https://serpapi.com/account.json", params={"api_key": key})
            elif provider == "openai":
                resp = await client.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            elif provider == "anthropic":
                resp = await client.get(
                    "https://api.anthropic.com/v1/models",
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                )
            elif provider == "openrouter":
                resp = await client.get(
                    "https://openrouter.ai/api/v1/auth/key",
                    headers={"Authorization": f"Bearer {key}"},
                )
            else:
                return False, f"Unsupported provider: {provider}"

        if resp.status_code == 200:
            return True, "Key verified."
        if resp.status_code in (401, 403):
            return False, f"Authentication rejected (HTTP {resp.status_code})."
        return False, f"Unexpected status HTTP {resp.status_code}."
    except Exception as exc:
        return False, _scrub(str(exc), key)[:180]
