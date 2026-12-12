"""
Maigret Service — broad username enumeration (top N sites) with
socid_extractor metadata parsing, ranked batch streaming, and deduplication
against Wave 2's curated social_service platforms.
"""
from __future__ import annotations

import asyncio
import importlib.resources
import logging
from typing import Any, Awaitable, Callable, Optional

from app.config import settings
from app.models import ConfidenceLevel, DiscoveredPivot, SocialProfile
from app.services.cache import _force_refresh_ctx, get_cache, make_cache_key

try:
    from maigret import search as maigret_search
    from maigret.sites import MaigretDatabase

    MAIGRET_AVAILABLE = True
    _IMPORT_ERROR: Optional[Exception] = None
except Exception as exc:
    maigret_search = None  # type: ignore[assignment]
    MaigretDatabase = None  # type: ignore[assignment]
    MAIGRET_AVAILABLE = False
    _IMPORT_ERROR = exc

_MAIGRET_LOGGER = logging.getLogger("nexusprobe.maigret")
_MAIGRET_LOGGER.setLevel(logging.WARNING)

CURATED_PLATFORMS_LOWER = {
    "github",
    "gitlab",
    "reddit",
    "hackernews",
    "bluesky",
    "bsky",
    "dev.to",
    "devto",
    "npm",
    "npmjs",
    "pypi",
    "mastodon",
    "youtube",
}

# Maigret sites to include even when outside top N (if not disabled in Maigret DB).
_MAJORSOCIAL_MAIGRET_PIN = ("instagram", "facebook")

_PIVOT_ID_KEYS = {
    "twitter_username": "twitter",
    "github_username": "github",
    "telegram_username": "telegram",
    "instagram_username": "instagram",
    "reddit_username": "reddit",
}

_db: Any = None
_db_lock = asyncio.Lock()


def _load_db_sync() -> Any:
    global _db
    if _db is not None:
        return _db
    if not MAIGRET_AVAILABLE or MaigretDatabase is None:
        return None
    db_path = str(importlib.resources.files("maigret").joinpath("resources/data.json"))
    _db = MaigretDatabase().load_from_path(db_path)
    return _db


async def get_maigret_db() -> Any:
    """Return cached MaigretDatabase, loading it off the event loop once."""
    if _db is not None:
        return _db
    async with _db_lock:
        if _db is not None:
            return _db
        return await asyncio.to_thread(_load_db_sync)


async def warm_up_maigret_db() -> None:
    """Warm up MaigretDatabase during FastAPI lifespan startup."""
    if not settings.maigret_enabled or not MAIGRET_AVAILABLE:
        if not MAIGRET_AVAILABLE:
            print(f"[Maigret] Unavailable ({_IMPORT_ERROR}); broad scan disabled.")
        return
    try:
        await get_maigret_db()
        print("[Maigret] Site database loaded.")
    except Exception as exc:
        print(f"[Maigret] Warm-up failed (non-fatal): {exc}")


def _pin_major_social_maigret_sites(
    db: Any,
    ranked_sites: dict[str, Any],
    filtered_items: list[tuple[str, Any]],
) -> list[tuple[str, Any]]:
    """Append enabled Instagram/Facebook Maigret sites missing from the top-N slice."""
    included_lower = {name.strip().lower() for name, _ in filtered_items}
    ranked_lower = {name.strip().lower() for name in ranked_sites}
    all_sites: dict[str, Any] = getattr(db, "sites", None) or {}
    out = list(filtered_items)
    for pin in _MAJORSOCIAL_MAIGRET_PIN:
        if pin in included_lower:
            continue
        match_name: Optional[str] = None
        match_site: Any = None
        for name, site in all_sites.items():
            low = name.strip().lower()
            if low != pin and not low.startswith(f"{pin} "):
                continue
            if getattr(site, "disabled", False):
                continue
            match_name, match_site = name, site
            break
        if match_name is None:
            continue
        # Already covered by the top-N slice; only pin when ranked outside that slice.
        if match_name.strip().lower() in ranked_lower:
            continue
        out.append((match_name, match_site))
        included_lower.add(match_name.strip().lower())
    return out


def merge_social_profiles(
    existing: list[SocialProfile],
    incoming: list[SocialProfile],
) -> list[SocialProfile]:
    """
    Merge SocialProfile lists deduplicating by (platform.lower(), normalized_url),
    always preferring curated social_service entries over maigret entries.
    """
    merged: dict[tuple[str, str], SocialProfile] = {}

    def _key(p: SocialProfile) -> tuple[str, str]:
        return (p.platform.strip().lower(), p.url.strip().rstrip("/").lower())

    for profile in existing:
        merged[_key(profile)] = profile

    for profile in incoming:
        k = _key(profile)
        cur = merged.get(k)
        if cur is None:
            merged[k] = profile
        elif profile.source == "social_service":
            merged[k] = profile
        elif cur.source == "social_service":
            pass
        elif cur.source == "maigret" and profile.source != "maigret":
            merged[k] = profile
        elif cur.source != "maigret" and profile.source == "maigret" and profile.extracted_fields:
            # Enrich curated entry with any extra socid_extractor fields
            combined_fields = {**profile.extracted_fields, **cur.extracted_fields}
            cur.extracted_fields = combined_fields
    return list(merged.values())


def _extract_profile_from_result(
    site_name: str,
    site_obj: Any,
    data: dict[str, Any],
    username: str,
    confidence: ConfidenceLevel,
    source_pivot: str,
) -> tuple[Optional[SocialProfile], list[DiscoveredPivot]]:
    status = data.get("status")
    if not status or not hasattr(status, "is_found") or not status.is_found():
        return None, []

    url_user = str(data.get("url_user") or "").strip()
    if not url_user:
        return None, []

    ids_raw = data.get("ids_data") or {}
    ids_data: dict[str, str] = {}
    if isinstance(ids_raw, dict):
        for k, v in ids_raw.items():
            if v is None:
                continue
            val_str = str(v).strip()
            if val_str:
                ids_data[str(k)] = val_str

    display_name = ids_data.get("fullname") or ids_data.get("name") or ids_data.get("username") or None
    bio = ids_data.get("bio") or ids_data.get("about") or ids_data.get("description") or None
    avatar_url = ids_data.get("avatar") or ids_data.get("image") or ids_data.get("photo") or None
    location = ids_data.get("location") or ids_data.get("country") or None

    raw_tags = getattr(site_obj, "tags", None) or data.get("tags") or []
    tags = [str(t) for t in raw_tags if t]

    skip_keys = {"fullname", "name", "bio", "about", "description", "avatar", "image", "photo", "location", "country"}
    extracted_fields = {
        k: v[:240]
        for k, v in ids_data.items()
        if k not in skip_keys and len(v) <= 500
    }

    pivots: list[DiscoveredPivot] = []
    for key, _svc in _PIVOT_ID_KEYS.items():
        val = ids_data.get(key)
        if val:
            cleaned = val.lstrip("@").strip()
            if len(cleaned) >= 2 and cleaned.lower() != username.lower() and " " not in cleaned:
                pivots.append(
                    DiscoveredPivot(
                        pivot_type="username",
                        value=cleaned,
                        source=f"maigret:{site_name}",
                        confidence=ConfidenceLevel.LOW,
                    )
                )

    profile = SocialProfile(
        platform=site_name,
        username=username,
        url=url_user,
        display_name=display_name,
        bio=bio,
        avatar_url=avatar_url,
        location=location,
        confidence=confidence,
        source_pivot=source_pivot,
        source="maigret",
        tags=tags,
        extracted_fields=extracted_fields,
    )
    return profile, pivots


async def scan_username_maigret(
    username: str,
    *,
    top_sites: Optional[int] = None,
    proxy: Optional[str] = None,
    confidence: ConfidenceLevel = ConfidenceLevel.HIGH,
    source_pivot: str = "maigret",
    on_batch: Optional[Callable[[list[SocialProfile], list[DiscoveredPivot]], Awaitable[None]]] = None,
) -> tuple[list[SocialProfile], list[DiscoveredPivot]]:
    """
    Scan a username across Maigret's top-ranked sites in batches,
    streaming partial findings via on_batch.
    """
    cleaned = username.strip().lstrip("@")
    if not cleaned or not settings.maigret_enabled or not MAIGRET_AVAILABLE or maigret_search is None:
        return [], []

    limit = top_sites or settings.maigret_top_sites
    cache = get_cache()
    cache_key = make_cache_key("maigret", f"{cleaned}:{limit}")
    if not _force_refresh_ctx.get():
        cached = await cache.get(cache_key)
        if isinstance(cached, dict):
            cached_profiles = [SocialProfile.model_validate(p) for p in cached.get("profiles", [])]
            cached_pivots = [DiscoveredPivot.model_validate(p) for p in cached.get("pivots", [])]
            if on_batch and (cached_profiles or cached_pivots):
                await on_batch(cached_profiles, cached_pivots)
            return cached_profiles, cached_pivots

    db = await get_maigret_db()
    if db is None:
        return [], []

    ranked_sites = db.ranked_sites_dict(
        top=limit,
        excluded_tags=settings.maigret_excluded_tags,
        disabled=False,
    )
    filtered_items = [
        (name, site)
        for name, site in ranked_sites.items()
        if name.strip().lower() not in CURATED_PLATFORMS_LOWER
    ]
    filtered_items = _pin_major_social_maigret_sites(db, ranked_sites, filtered_items)

    if not filtered_items:
        return [], []

    batch_size = max(10, settings.maigret_batch_size)
    all_profiles: list[SocialProfile] = []
    all_pivots: list[DiscoveredPivot] = []
    seen_pivot_vals: set[str] = set()
    effective_proxy = proxy or settings.http_proxy or None

    for i in range(0, len(filtered_items), batch_size):
        chunk_dict = dict(filtered_items[i : i + batch_size])
        try:
            raw_results = await maigret_search(
                username=cleaned,
                site_dict=chunk_dict,
                logger=_MAIGRET_LOGGER,
                timeout=settings.maigret_timeout,
                is_parsing_enabled=True,
                proxy=effective_proxy,
            )
        except Exception as exc:
            print(f"[Maigret] Batch failed for '{cleaned}': {exc}")
            continue

        batch_profiles: list[SocialProfile] = []
        batch_pivots: list[DiscoveredPivot] = []

        if isinstance(raw_results, dict):
            for site_name, data in raw_results.items():
                if not isinstance(data, dict):
                    continue
                profile, found_pivots = _extract_profile_from_result(
                    site_name=site_name,
                    site_obj=chunk_dict.get(site_name),
                    data=data,
                    username=cleaned,
                    confidence=confidence,
                    source_pivot=source_pivot,
                )
                if profile:
                    batch_profiles.append(profile)
                    all_profiles.append(profile)
                for pv in found_pivots:
                    key = pv.value.lower()
                    if key not in seen_pivot_vals and len(all_pivots) < 5:
                        seen_pivot_vals.add(key)
                        batch_pivots.append(pv)
                        all_pivots.append(pv)

        if on_batch and (batch_profiles or batch_pivots):
            await on_batch(batch_profiles, batch_pivots)

    if all_profiles:
        await cache.set(
            cache_key,
            {
                "profiles": [p.model_dump(mode="json") for p in all_profiles],
                "pivots": [p.model_dump(mode="json") for p in all_pivots],
            },
        )

    return all_profiles, all_pivots
