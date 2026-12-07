"""
Wayback Machine CDX API Service — discovers historical snapshots and notable
archived pages (/about, /resume, /cv, .pdf) for personal/custom domains and blogs.
"""
from __future__ import annotations

import asyncio
import re
from typing import Optional
from urllib.parse import urlparse

import httpx

from app.config import settings
from app.models import WaybackResult, WaybackSnapshot

_CDX_URL = "https://web.archive.org/cdx/search/cdx"

_FREEMAIL_AND_SOCIAL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
    "github.com",
    "gitlab.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "reddit.com",
    "bsky.app",
    "youtube.com",
    "medium.com",
    "dev.to",
    "keybase.io",
    "gravatar.com",
}

_NOTABLE_RE = re.compile(
    r"/(about|resume|cv|bio|portfolio|contact|press|talks|publications|whoami)(\b|/|\.|$)|\.pdf$",
    re.IGNORECASE,
)


def _normalize_target(raw: str) -> Optional[tuple[str, str]]:
    """Return (normalized_url_or_host, matchType) or None if excluded."""
    val = raw.strip()
    if not val:
        return None
    if not val.startswith(("http://", "https://")):
        val = f"https://{val}"
    parsed = urlparse(val)
    host = (parsed.netloc or "").lower().split(":")[0]
    if not host or "." not in host:
        return None
    base_host = host[4:] if host.startswith("www.") else host
    if base_host in _FREEMAIL_AND_SOCIAL_DOMAINS:
        return None

    path = (parsed.path or "").strip("/")
    if path:
        return (f"{host}/{path}", "prefix")
    return (host, "host")


def _fmt_date(ts: str) -> Optional[str]:
    if len(ts) >= 8 and ts[:8].isdigit():
        return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
    return None


def _categorize(url: str) -> str:
    low = url.lower()
    if "resume" in low or "/cv" in low or low.endswith(".pdf"):
        return "resume"
    if "about" in low or "bio" in low or "whoami" in low:
        return "about"
    if "portfolio" in low or "talks" in low or "publications" in low:
        return "portfolio"
    return "archive"


async def fetch_wayback_for_url(raw_target: str) -> Optional[WaybackResult]:
    norm = _normalize_target(raw_target)
    if not norm:
        return None
    target_val, match_type = norm

    try:
        async with httpx.AsyncClient(
            timeout=settings.wayback_timeout_s,
            proxy=settings.http_proxy or None,
        ) as client:
            resp = await client.get(
                _CDX_URL,
                params={
                    "url": target_val,
                    "matchType": match_type,
                    "output": "json",
                    "fl": "timestamp,original,mimetype,statuscode",
                    "filter": "statuscode:200",
                    "collapse": "urlkey",
                    "limit": 500,
                },
            )
            if resp.status_code != 200:
                return None

            rows = resp.json()
            if not isinstance(rows, list) or len(rows) <= 1:
                return None

            data_rows = rows[1:]
            timestamps: list[str] = []
            notable: list[WaybackSnapshot] = []
            seen_notable: set[str] = set()

            for row in data_rows:
                if not isinstance(row, list) or len(row) < 2:
                    continue
                ts = str(row[0] or "").strip()
                orig = str(row[1] or "").strip()
                if ts:
                    timestamps.append(ts)
                if orig and _NOTABLE_RE.search(orig) and orig not in seen_notable and len(notable) < 10:
                    seen_notable.add(orig)
                    notable.append(
                        WaybackSnapshot(
                            original_url=orig,
                            archive_url=f"https://web.archive.org/web/{ts}/{orig}",
                            timestamp=ts,
                            category=_categorize(orig),
                        )
                    )

            first_cap = _fmt_date(min(timestamps)) if timestamps else None
            last_cap = _fmt_date(max(timestamps)) if timestamps else None
            return WaybackResult(
                target_url=target_val,
                snapshot_count=len(data_rows),
                first_capture=first_cap,
                last_capture=last_cap,
                notable_urls=notable,
            )
    except Exception as exc:
        print(f"[Wayback] Error for '{raw_target}': {exc}")
        return None


async def fetch_wayback_profiles(targets: list[str]) -> list[WaybackResult]:
    """Query Wayback CDX for up to 3 deduplicated non-freemail/non-social targets."""
    deduped: list[str] = []
    seen: set[str] = set()
    for t in targets:
        norm = _normalize_target(t)
        if not norm:
            continue
        key = norm[0].lower()
        if key not in seen:
            seen.add(key)
            deduped.append(t)
        if len(deduped) >= 3:
            break

    if not deduped:
        return []

    results = await asyncio.gather(*(fetch_wayback_for_url(t) for t in deduped), return_exceptions=True)
    return [r for r in results if isinstance(r, WaybackResult)]


fetch_wayback_archives = fetch_wayback_profiles
