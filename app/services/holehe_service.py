"""
Holehe service - checks which web services have an account associated with the email.
Runs Holehe's native trio-based Python modules in-process via a worker thread
(avoiding subprocess/--json issues and preserving recovery hints & telemetry).
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
import trio
from holehe.core import get_functions, import_submodules

from app.models import AccountEntry

# Category mapping for known services
SERVICE_CATEGORIES = {
    "github": "developer", "gitlab": "developer", "bitbucket": "developer",
    "stackoverflow": "developer", "hackerrank": "developer", "replit": "developer",
    "docker": "developer", "codepen": "developer", "codecademy": "developer",
    "twitter": "social", "instagram": "social", "facebook": "social",
    "tiktok": "social", "snapchat": "social", "reddit": "social",
    "pinterest": "social", "tumblr": "social", "flickr": "social",
    "discord": "social", "imgur": "social", "quora": "social",
    "linkedin": "professional", "xing": "professional", "angellist": "professional",
    "amazon": "shopping", "ebay": "shopping", "etsy": "shopping",
    "spotify": "entertainment", "netflix": "entertainment", "lastfm": "entertainment",
    "soundcloud": "entertainment", "patreon": "entertainment",
    "steam": "gaming", "epicgames": "gaming", "roblox": "gaming",
    "protonmail": "email", "zoho": "email",
    "wordpress": "blogging", "medium": "blogging", "substack": "blogging",
    "paypal": "finance", "coinbase": "finance", "binance": "finance", "venmo": "finance",
    "dropbox": "storage", "box": "storage",
    "duolingo": "education", "coursera": "education", "udemy": "education",
    "adobe": "productivity", "atlassian": "productivity", "evernote": "productivity",
    "gravatar": "identity", "google": "identity", "firefox": "identity",
}

_TLD_SUFFIX_RE = re.compile(r"\.(com|net|org|io|co|app|tv|me|gg|fm|ch|fr|ru|uk)$")
_CACHED_FUNCTIONS: Optional[List[Any]] = None

_PER_MODULE_TIMEOUT_S = 8.0
_OVERALL_TIMEOUT_S = 45.0
_MAX_CONCURRENCY = 25


def _normalize_service_key(service_name: str) -> str:
    """Normalize a service name for category lookup."""
    key = service_name.strip().lower()
    return _TLD_SUFFIX_RE.sub("", key)


def _get_category(service_name: str) -> str:
    return SERVICE_CATEGORIES.get(_normalize_service_key(service_name), "other")


def _get_holehe_functions() -> List[Any]:
    """Load and cache Holehe site check functions once."""
    global _CACHED_FUNCTIONS
    if _CACHED_FUNCTIONS is None:
        modules = import_submodules("holehe.modules")
        _CACHED_FUNCTIONS = get_functions(modules)
    return _CACHED_FUNCTIONS


async def _run_single_module(
    fn: Any,
    email: str,
    client: httpx.AsyncClient,
    out: List[Dict[str, Any]],
    limiter: trio.CapacityLimiter,
    stats: Dict[str, int],
) -> None:
    """Execute one Holehe module with concurrency & timeout guards."""
    async with limiter:
        stats["checked"] += 1
        before_len = len(out)
        with trio.move_on_after(_PER_MODULE_TIMEOUT_S) as cancel_scope:
            try:
                await fn(email, client, out)
            except Exception:
                stats["errored"] += 1
                return
        if cancel_scope.cancelled_caught:
            stats["timed_out"] += 1
        elif len(out) > before_len:
            latest = out[-1]
            if latest.get("rateLimit"):
                stats["rate_limited"] += 1


async def _run_holehe_trio(email: str) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Run all Holehe modules inside a Trio nursery."""
    functions = _get_holehe_functions()
    out: List[Dict[str, Any]] = []
    stats: Dict[str, int] = {
        "checked": 0,
        "found": 0,
        "rate_limited": 0,
        "timed_out": 0,
        "errored": 0,
    }
    limiter = trio.CapacityLimiter(_MAX_CONCURRENCY)

    async with httpx.AsyncClient(timeout=_PER_MODULE_TIMEOUT_S, follow_redirects=True) as client:
        with trio.move_on_after(_OVERALL_TIMEOUT_S):
            async with trio.open_nursery() as nursery:
                for fn in functions:
                    nursery.start_soon(_run_single_module, fn, email, client, out, limiter, stats)

    return out, stats


def _parse_holehe_output(raw_items: List[Dict[str, Any]]) -> List[AccountEntry]:
    """Convert raw Holehe module dicts into deduplicated AccountEntry models."""
    entries: List[AccountEntry] = []
    seen_services: set[str] = set()

    for item in raw_items:
        if not isinstance(item, dict) or not item.get("exists"):
            continue
        name = str(item.get("name") or "Unknown").strip()
        key = name.lower()
        if key in seen_services:
            continue
        seen_services.add(key)

        domain = str(item.get("domain") or "").strip()
        url = f"https://{domain}" if domain and not domain.startswith("http") else (domain or None)

        extra: Dict[str, Any] = {}
        if domain:
            extra["domain"] = domain
        if item.get("emailrecovery"):
            extra["email_recovery"] = item["emailrecovery"]
        if item.get("phoneNumber"):
            extra["phone_number"] = item["phoneNumber"]
        if item.get("others") is not None:
            extra["others"] = item["others"]

        entries.append(
            AccountEntry(
                service=name,
                exists=True,
                url=url,
                category=_get_category(name),
                extra=extra,
            )
        )

    return entries


async def check_accounts_with_telemetry(email: str) -> Tuple[List[AccountEntry], Dict[str, int]]:
    """Run Holehe in-process and return (entries, telemetry_stats)."""
    try:
        raw_items, stats = await asyncio.to_thread(trio.run, _run_holehe_trio, email)
        entries = _parse_holehe_output(raw_items)
        stats["found"] = len(entries)
        return entries, stats
    except Exception as exc:
        print(f"[Holehe] In-process execution error: {exc}")
        return [], {"checked": 0, "found": 0, "rate_limited": 0, "timed_out": 0, "errored": 1}


async def check_accounts(email: str) -> List[AccountEntry]:
    """Check account registrations via Holehe (in-process async)."""
    entries, _ = await check_accounts_with_telemetry(email)
    return entries
