"""
OSINT Runner — 3-Wave Streaming Pivot & Enrichment Orchestrator.

Wave 1 (Seed): Runs direct lookups for the given target (email / username / name / domain).
Pivot Extraction: Extracts high/medium-confidence usernames, names, emails, and domains.
Wave 2 (Enrichment): Fans out to Keybase, curated social checkers, GitHub username fallback,
and targeted SERP/LinkedIn dorks.
Wave 3 (Broad Scan): Conditionally runs Maigret on HIGH-confidence handles and streams
ranked batches over the SSE event bus.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import inspect
import json
import os
import time
import weakref
from typing import Any, Dict, List, Optional

from app import database
from app.config import settings
from app.models import (
    ConfidenceLevel,
    DiscoveredPivot,
    DomainContact,
    DomainResult,
    Experience,
    ExperienceEntry,
    GitHubProfile,
    GoogleEcosystem,
    GravatarResult,
    KeybaseResult,
    ModuleStatus,
    OsintResults,
    PgpResult,
    PhoneResult,
    ProfessionalProfile,
    PublicRecordsResult,
    SearchType,
    SocialProfile,
)
from app.services.cache import reset_force_refresh, set_force_refresh
from app.services.domain_service import fetch_domain_intel
from app.services.dork_service import fetch_dork_results, fetch_major_social_serp_profiles
from app.services.event_bus import event_bus
from app.services.github_service import fetch_github_profile
from app.services.google_service import fetch_google_ecosystem
from app.services.gravatar_service import fetch_gravatar
from app.services.handle_generator import generate_handle_candidates
from app.services.holehe_service import check_accounts_with_telemetry
from app.services.keybase_service import fetch_keybase_profile
from app.services.maigret_service import (
    MAIGRET_AVAILABLE,
    merge_social_profiles,
    scan_username_maigret,
)
from app.services.optout import is_opted_out
from app.services.pgp_service import fetch_pgp_profile
from app.services.phone_service import analyze_phone
from app.services.professional import (
    EnrichmentContext,
    run_professional_enrichment,
    sync_experience_from_professional,
)
from app.services.professional.hunter_adapter import search_hunter_domain
from app.services.public import run_public_records
from app.services.resolver import resolve_entities
from app.services.risk_scoring import calculate_risk
from app.services.social_service import check_social_profiles
from app.services.xposedornot_service import fetch_breaches

_GENERIC_USERNAMES = {
    "info",
    "admin",
    "support",
    "contact",
    "hello",
    "mail",
    "sales",
    "noreply",
    "no-reply",
    "test",
    "user",
    "root",
    "webmaster",
    "help",
}

_FREEMAIL_DOMAINS = {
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
}


def _holehe_found_google(accounts) -> bool:
    for acc in accounts:
        if not acc.exists:
            continue
        key = acc.service.lower().replace(".com", "")
        if key == "google":
            return True
    return False


def _has_google_profile_data(google_result: GoogleEcosystem) -> bool:
    return bool(
        google_result.user_id
        or google_result.avatar_url
        or google_result.maps_reviews
        or google_result.local_guide
    )


def _resolve_google_result(google_result, accounts):
    if google_result and google_result.found:
        return google_result
    if _holehe_found_google(accounts):
        return GoogleEcosystem(found=True)
    return google_result or GoogleEcosystem(found=False)


MAX_CONCURRENT_SEARCHES = max(1, int(os.getenv("MAX_CONCURRENT_SEARCHES", "3")))
_LOOP_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)
_SEARCH_LOCKS: dict[str, asyncio.Lock] = {}
_ACTIVE_DEEP_SCANS: set[tuple[str, str]] = set()


def _get_search_semaphore() -> asyncio.Semaphore:
    """Return a per-event-loop semaphore to cap concurrent OSINT scans."""
    loop = asyncio.get_running_loop()
    sem = _LOOP_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(MAX_CONCURRENT_SEARCHES)
        _LOOP_SEMAPHORES[loop] = sem
    return sem


def _get_search_lock(search_id: str) -> asyncio.Lock:
    lock = _SEARCH_LOCKS.get(search_id)
    if lock is None:
        lock = asyncio.Lock()
        _SEARCH_LOCKS[search_id] = lock
    return lock


def is_deep_scan_active(search_id: str, handle: str) -> bool:
    return (search_id, handle.strip().lstrip("@").lower()) in _ACTIVE_DEEP_SCANS


_current_search_id: ContextVar[Optional[str]] = ContextVar("_current_search_id", default=None)


def _emit_module_progress(
    module: str,
    status: str,
    *,
    duration_ms: Optional[int] = None,
    findings_count: int = 0,
    error_code: Optional[str] = None,
) -> None:
    sid = _current_search_id.get()
    if not sid:
        return
    event_bus.publish(
        sid,
        "module_progress",
        {
            "search_id": sid,
            "module": module,
            "status": status,
            "duration_ms": duration_ms,
            "findings_count": findings_count,
            "error_code": error_code,
        },
    )


async def _run_module(
    name: str,
    coro,
    default,
    errors: Dict[str, str],
    *,
    wave: int = 1,
    statuses: Optional[List[ModuleStatus]] = None,
):
    """Run an OSINT module safely, recording any exception and optional ModuleStatus."""
    started = time.perf_counter()
    _emit_module_progress(name, "running")
    try:
        res = await coro
        duration_ms = int((time.perf_counter() - started) * 1000)
        items_found = _count_module_items(res)
        if statuses is not None:
            statuses.append(
                ModuleStatus(
                    module=name,
                    wave=wave,
                    state="ok",
                    items_found=items_found,
                    duration_ms=duration_ms,
                )
            )
        _emit_module_progress(name, "completed", duration_ms=duration_ms, findings_count=items_found)
        return res
    except asyncio.TimeoutError:
        duration_ms = int((time.perf_counter() - started) * 1000)
        errors[name] = "timeout"
        if statuses is not None:
            statuses.append(
                ModuleStatus(
                    module=name,
                    wave=wave,
                    state="timeout",
                    duration_ms=duration_ms,
                    detail="Module timed out",
                )
            )
        _emit_module_progress(name, "error", duration_ms=duration_ms, error_code="timeout")
        return default
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        print(f"[Runner] Module '{name}' failed: {exc}")
        errors[name] = str(exc)
        if statuses is not None:
            statuses.append(
                ModuleStatus(
                    module=name,
                    wave=wave,
                    state="error",
                    duration_ms=duration_ms,
                    detail=str(exc)[:180],
                )
            )
        err_code = "rate_limited" if "429" in str(exc) or "rate limit" in str(exc).lower() else "error"
        _emit_module_progress(name, err_code, duration_ms=duration_ms, error_code=err_code)
        return default


def _count_module_items(res: Any) -> int:
    if res is None:
        return 0
    if isinstance(res, list):
        return len(res)
    if isinstance(res, tuple) and res and isinstance(res[0], list):
        return len(res[0])
    if hasattr(res, "found"):
        return 1 if getattr(res, "found") else 0
    return 0


def _extract_pivots(
    *,
    query: str,
    target_type: SearchType,
    gravatar_result: GravatarResult,
    github_result: GitHubProfile,
    pgp_result: PgpResult,
    keybase_result: KeybaseResult,
) -> list[DiscoveredPivot]:
    """Extract, normalize, and deduplicate identity pivots from Wave 1/2 outputs."""
    rank = {ConfidenceLevel.HIGH: 3, ConfidenceLevel.MEDIUM: 2, ConfidenceLevel.LOW: 1}
    deduped: dict[tuple[str, str], DiscoveredPivot] = {}

    def _add(pivot_type: str, value: Optional[str], source: str, conf: ConfidenceLevel) -> None:
        if not value:
            return
        cleaned = value.strip()
        if pivot_type == "username":
            cleaned = cleaned.lstrip("@")
        if len(cleaned) < 2:
            return
        key = (pivot_type, cleaned.lower())
        existing = deduped.get(key)
        if existing is None or rank[conf] > rank[existing.confidence]:
            deduped[key] = DiscoveredPivot(
                pivot_type=pivot_type,  # type: ignore[arg-type]
                value=cleaned,
                source=source,
                confidence=conf,
            )

    if target_type == SearchType.EMAIL:
        _add("email", query.lower(), "input.email", ConfidenceLevel.HIGH)
        _, _, domain = query.partition("@")
        known_name = (
            (gravatar_result.display_name if gravatar_result and gravatar_result.found else None)
            or (github_result.name if github_result and github_result.found else None)
            or (pgp_result.names[0] if pgp_result and pgp_result.found and pgp_result.names else None)
        )
        for cand in generate_handle_candidates(query, display_name=known_name, max_candidates=4):
            _add("username", cand.handle, cand.source, ConfidenceLevel.MEDIUM)
        if domain and domain.lower() not in _FREEMAIL_DOMAINS:
            _add("domain", domain.lower(), "email.domain", ConfidenceLevel.HIGH)
    elif target_type == SearchType.USERNAME:
        _add("username", query, "input.username", ConfidenceLevel.HIGH)
    elif target_type == SearchType.NAME:
        _add("name", query, "input.name", ConfidenceLevel.HIGH)
    elif target_type == SearchType.DOMAIN:
        _add("domain", query.lower(), "input.domain", ConfidenceLevel.HIGH)

    if gravatar_result and gravatar_result.found:
        if gravatar_result.preferred_username:
            _add("username", gravatar_result.preferred_username, "gravatar.preferred_username", ConfidenceLevel.HIGH)
        if gravatar_result.display_name and gravatar_result.display_name != gravatar_result.preferred_username:
            _add("name", gravatar_result.display_name, "gravatar.display_name", ConfidenceLevel.HIGH)
        for acc in gravatar_result.accounts:
            if acc.username:
                _add("username", acc.username, f"gravatar.{acc.shortname.lower()}", ConfidenceLevel.HIGH)
            if acc.url:
                _add("social_url", acc.url, f"gravatar.{acc.shortname.lower()}", ConfidenceLevel.HIGH)

    if github_result and github_result.found:
        if github_result.username:
            _add("username", github_result.username, "github.login", ConfidenceLevel.HIGH)
        if github_result.twitter_username:
            _add("username", github_result.twitter_username, "github.twitter_username", ConfidenceLevel.HIGH)
        if github_result.name:
            _add("name", github_result.name, "github.name", ConfidenceLevel.HIGH)
        for c_email in github_result.commit_emails:
            _add("email", c_email, "github.commits", ConfidenceLevel.MEDIUM)
        for c_name in github_result.commit_names:
            _add("name", c_name, "github.commits", ConfidenceLevel.MEDIUM)

    if pgp_result and pgp_result.found:
        for name in pgp_result.names:
            _add("name", name, "pgp.uid", ConfidenceLevel.HIGH)
        for p_email in pgp_result.emails:
            _add("email", p_email, "pgp.uid", ConfidenceLevel.HIGH)

    if keybase_result and keybase_result.found:
        if keybase_result.username:
            _add("username", keybase_result.username, "keybase.username", ConfidenceLevel.HIGH)
        if keybase_result.full_name:
            _add("name", keybase_result.full_name, "keybase.full_name", ConfidenceLevel.HIGH)
        for proof in keybase_result.proofs:
            _add("username", proof.nametag, f"keybase.{proof.proof_type}", ConfidenceLevel.HIGH)

    pivots = list(deduped.values())
    pivots.sort(key=lambda p: rank[p.confidence], reverse=True)
    return pivots


def _assemble_results(
    *,
    query: str,
    target_type: SearchType,
    email_seed: str,
    gravatar_result: GravatarResult,
    github_result: GitHubProfile,
    google_result: GoogleEcosystem,
    pgp_result: PgpResult,
    keybase_result: KeybaseResult,
    pivots: list[DiscoveredPivot],
    social_profiles: list[SocialProfile],
    professional_result: Optional[ProfessionalProfile] = None,
    public_records_result: Optional[PublicRecordsResult] = None,
    phone_result: Optional[PhoneResult] = None,
    breaches: list = [],
    accounts: list = [],
    domain_result: Optional[DomainResult] = None,
    dork_results: list = [],
    errors: Dict[str, str] = {},
    module_statuses: Optional[List[ModuleStatus]] = None,
) -> OsintResults:
    profiles: List[Dict[str, Any]] = []
    real_photos: List[Dict[str, str]] = []
    photos: List[Dict[str, str]] = []
    seen_profile_keys: set[tuple[str, str]] = set()
    seen_real_photo_urls: set[str] = set()

    def _add_real_photo(platform: str, url: Optional[str]) -> None:
        if not url or url in seen_real_photo_urls:
            return
        seen_real_photo_urls.add(url)
        real_photos.append({"platform": platform, "url": url})

    def _add_profile(entry: Dict[str, Any]) -> None:
        key = (str(entry.get("platform", "")).lower(), str(entry.get("url", "")).lower())
        if key in seen_profile_keys:
            return
        seen_profile_keys.add(key)
        profiles.append(entry)

    if gravatar_result and gravatar_result.found:
        if gravatar_result.has_custom_avatar and gravatar_result.avatar_url:
            _add_real_photo("Gravatar", gravatar_result.avatar_url)
        if gravatar_result.avatar_url:
            photos.append({"platform": "Gravatar", "url": gravatar_result.avatar_url})
        _add_profile({
            "platform": "Gravatar",
            "avatar_url": gravatar_result.avatar_url,
            "name": gravatar_result.display_name or query,
            "username": gravatar_result.preferred_username or gravatar_result.display_name or "",
            "url": gravatar_result.profile_url or "",
            "status": "Active",
            "details": {"type": "Profile", "location": gravatar_result.location},
        })
        for g_acc in gravatar_result.accounts:
            _add_profile({
                "platform": g_acc.shortname.title(),
                "avatar_url": f"https://www.google.com/s2/favicons?domain={g_acc.domain or g_acc.shortname + '.com'}&sz=128",
                "name": g_acc.username or g_acc.shortname.title(),
                "username": g_acc.username or "",
                "url": g_acc.url or "",
                "status": "Verified (Gravatar)",
                "details": {"type": "Verified Link", "confidence": "high"},
            })

    if github_result and github_result.found:
        if github_result.avatar_url:
            _add_real_photo("GitHub", github_result.avatar_url)
            photos.append({"platform": "GitHub", "url": github_result.avatar_url})
        _add_profile({
            "platform": "GitHub",
            "avatar_url": github_result.avatar_url or "",
            "name": github_result.name or github_result.username,
            "username": github_result.username or "",
            "url": github_result.html_url or "",
            "status": "Active",
            "details": {
                "followers": github_result.followers,
                "company": github_result.company,
                "location": github_result.location,
                "public_repos": github_result.public_repos,
                "bio": github_result.bio,
                "blog": github_result.blog,
                "twitter_username": github_result.twitter_username,
                "created_at": github_result.created_at,
            },
        })

    if keybase_result and keybase_result.found:
        if keybase_result.avatar_url:
            _add_real_photo("Keybase", keybase_result.avatar_url)
            photos.append({"platform": "Keybase", "url": keybase_result.avatar_url})
        _add_profile({
            "platform": "Keybase",
            "avatar_url": keybase_result.avatar_url or "",
            "name": keybase_result.full_name or keybase_result.username or "Keybase",
            "username": keybase_result.username or "",
            "url": keybase_result.profile_url or "",
            "status": "Active",
            "details": {
                "type": "Cryptographic Proofs",
                "proofs": len(keybase_result.proofs),
                "bio": keybase_result.bio,
            },
        })

    for sp in social_profiles:
        if sp.avatar_url:
            _add_real_photo(sp.platform, sp.avatar_url)
            photos.append({"platform": sp.platform, "url": sp.avatar_url})
        _add_profile({
            "platform": sp.platform,
            "avatar_url": sp.avatar_url or "",
            "name": sp.display_name or sp.username,
            "username": sp.username,
            "url": sp.url,
            "status": f"Found ({sp.confidence.value})",
            "details": {
                "bio": sp.bio,
                "followers": sp.followers,
                "location": sp.location,
                "confidence": sp.confidence.value,
                "source_pivot": sp.source_pivot,
                "source": sp.source,
            },
        })

    if google_result and google_result.found and _has_google_profile_data(google_result):
        if google_result.avatar_url:
            _add_real_photo("Google", google_result.avatar_url)
            photos.append({"platform": "Google", "url": google_result.avatar_url})
        maps_url = (
            f"https://www.google.com/maps/contrib/{google_result.user_id}/reviews"
            if google_result.user_id
            else ""
        )
        google_details: Dict[str, Any] = {
            "type": "Public Profile" if google_result.user_id else "Registered",
            "local_guide": "Yes" if google_result.local_guide else "No",
        }
        if google_result.maps_reviews:
            google_details["reviews"] = f"{len(google_result.maps_reviews)} Maps Reviews"
        _add_profile({
            "platform": "Google",
            "avatar_url": google_result.avatar_url or "",
            "name": "Google Account",
            "username": email_seed.split("@")[0] if "@" in email_seed else query,
            "url": maps_url,
            "status": "Active",
            "details": google_details,
        })

    for acc in accounts:
        if acc.exists and acc.service:
            if google_result and google_result.found and acc.service.lower().replace(".com", "") == "google":
                continue
            domain = f"{acc.service}.com" if "." not in acc.service else acc.service
            favicon_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=128"
            photos.append({"platform": acc.service.title(), "url": favicon_url})
            _add_profile({
                "platform": acc.service.title(),
                "avatar_url": favicon_url,
                "name": f"{acc.service.title()} Account",
                "username": acc.username or "",
                "url": acc.url or "",
                "status": "Active",
                "details": {
                    "type": "Registered",
                    "category": getattr(acc, "category", "other"),
                },
            })

    has_domain_intel = bool(
        domain_result
        and (
            domain_result.registrar
            or domain_result.mx_records
            or domain_result.spf_record
            or domain_result.dmarc_record
            or domain_result.subdomains
        )
    )
    risk = calculate_risk(
        breaches=breaches,
        accounts=accounts,
        has_gravatar=bool(gravatar_result and gravatar_result.found),
        has_domain_intel=has_domain_intel,
        dorks=dork_results,
    )

    experience = Experience(found=bool(github_result and getattr(github_result, "company", None)), entries=[])
    if github_result and getattr(github_result, "company", None):
        experience.entries.append(
            ExperienceEntry(
                company=github_result.company,
                role="Contributor / Developer",
                date_range="Present",
            )
        )

    primary_avatar = None
    if real_photos:
        primary_avatar = real_photos[0].get("url")
    elif google_result and getattr(google_result, "avatar_url", None):
        primary_avatar = google_result.avatar_url
    elif github_result and getattr(github_result, "avatar_url", None):
        primary_avatar = github_result.avatar_url
    elif gravatar_result and getattr(gravatar_result, "avatar_url", None):
        primary_avatar = gravatar_result.avatar_url

    resolved_email = email_seed or next((p.value for p in pivots if p.pivot_type == "email"), "")

    assembled = OsintResults(
        email=resolved_email,
        target=query,
        target_type=target_type,
        gravatar=gravatar_result,
        github=github_result,
        google_data=google_result,
        pgp=pgp_result,
        keybase=keybase_result,
        pivots=pivots,
        social_profiles=social_profiles,
        professional=professional_result,
        public_records=public_records_result,
        phone=phone_result,
        experience=experience,
        breaches=breaches,
        breach_count=len(breaches),
        accounts=accounts,
        account_count=len([a for a in accounts if a.exists]),
        domain=domain_result,
        risk=risk,
        dorks=dork_results,
        errors=errors,
        real_photos=real_photos,
        photos=photos,
        profiles=profiles,
        primary_avatar=primary_avatar,
        module_statuses=list(module_statuses or []),
    )
    if professional_result:
        sync_experience_from_professional(assembled, professional_result)
    return assembled


def _extract_phase3_pivots(
    professional_result: Optional[ProfessionalProfile],
    public_records_result: Optional[PublicRecordsResult],
) -> list[DiscoveredPivot]:
    found: list[DiscoveredPivot] = []
    if professional_result:
        if professional_result.current_company_domain:
            found.append(
                DiscoveredPivot(
                    pivot_type="domain",
                    value=professional_result.current_company_domain.lower(),
                    source=professional_result.provider,
                    confidence=professional_result.confidence,
                )
            )
        if professional_result.full_name:
            found.append(
                DiscoveredPivot(
                    pivot_type="name",
                    value=professional_result.full_name,
                    source=professional_result.provider,
                    confidence=professional_result.confidence,
                )
            )
        for url in professional_result.social_urls:
            u = url.rstrip("/")
            if any(h in u.lower() for h in ("github.com/", "twitter.com/", "x.com/", "medium.com/@")):
                handle = u.rsplit("/", 1)[-1].lstrip("@")
                if len(handle) >= 2:
                    found.append(
                        DiscoveredPivot(
                            pivot_type="username",
                            value=handle,
                            source=professional_result.provider,
                            confidence=professional_result.confidence,
                        )
                    )
    if public_records_result:
        for wb in public_records_result.wayback:
            if wb.target_url and "." in wb.target_url:
                found.append(
                    DiscoveredPivot(
                        pivot_type="domain",
                        value=wb.target_url.lower(),
                        source="wayback",
                        confidence=ConfidenceLevel.MEDIUM,
                    )
                )
    return found


def _promote_corroborated_pivots(
    pivots: list[DiscoveredPivot],
    *,
    accounts: list,
    social_profiles: list[SocialProfile],
    github_result: Optional[GitHubProfile],
    keybase_result: Optional[KeybaseResult],
) -> tuple[list[DiscoveredPivot], list[DiscoveredPivot]]:
    """
    Promote MEDIUM username pivots to HIGH when corroborated by:
      1) Holehe email registration overlap on the same platform, OR
      2) >= 2 Wave 2 platforms finding the handle with profile metadata, OR
      3) High-entropy handle (len >= 8 with digits) + rich metadata on >= 1 platform.
    Returns (updated_pivots, newly_promoted_pivots).
    """
    holehe_platforms = {
        acc.service.lower().replace(".com", "").replace(".", "")
        for acc in accounts
        if getattr(acc, "exists", False) and getattr(acc, "service", None)
    }

    by_handle: dict[str, list[SocialProfile]] = {}
    for sp in social_profiles:
        by_handle.setdefault(sp.username.lower(), []).append(sp)

    newly_promoted: list[DiscoveredPivot] = []
    for pv in pivots:
        if pv.pivot_type != "username" or pv.confidence == ConfidenceLevel.HIGH:
            continue
        h = pv.value.lower()
        hits = by_handle.get(h, [])
        hit_platforms = {sp.platform.lower().replace(".", "") for sp in hits}
        if github_result and github_result.found and (github_result.username or "").lower() == h:
            hit_platforms.add("github")
        if keybase_result and keybase_result.found and (keybase_result.username or "").lower() == h:
            hit_platforms.add("keybase")

        has_holehe_overlap = bool(holehe_platforms & hit_platforms)
        rich_hits = [sp for sp in hits if sp.display_name or sp.bio or sp.avatar_url]
        high_entropy = len(h) >= 8 and any(ch.isdigit() for ch in h)

        if has_holehe_overlap or len(rich_hits) >= 2 or (high_entropy and len(rich_hits) >= 1):
            pv.confidence = ConfidenceLevel.HIGH
            pv.source = f"{pv.source}+corroborated"
            newly_promoted.append(pv)

    return pivots, newly_promoted


def _merge_pivots(existing: list[DiscoveredPivot], incoming: list[DiscoveredPivot]) -> list[DiscoveredPivot]:
    rank = {ConfidenceLevel.HIGH: 3, ConfidenceLevel.MEDIUM: 2, ConfidenceLevel.LOW: 1}
    by_key: dict[tuple[str, str], DiscoveredPivot] = {
        (p.pivot_type, p.value.lower()): p for p in existing
    }
    for pv in incoming:
        k = (pv.pivot_type, pv.value.lower())
        cur = by_key.get(k)
        if cur is None:
            by_key[k] = pv
        else:
            if rank[pv.confidence] > rank[cur.confidence]:
                pv.deep_scanned = cur.deep_scanned or pv.deep_scanned
                by_key[k] = pv
            elif pv.deep_scanned:
                cur.deep_scanned = True
    merged = list(by_key.values())
    merged.sort(key=lambda p: rank[p.confidence], reverse=True)
    return merged


async def run_osint(
    search_id: str,
    query: str,
    target_type: SearchType = SearchType.EMAIL,
    force_refresh: bool = False,
) -> None:
    """3-Wave Streaming OSINT orchestrator supporting email, username, name, domain, and phone."""
    sem = _get_search_semaphore()
    async with sem:
        refresh_token = set_force_refresh(force_refresh)
        sid_token = _current_search_id.set(search_id)
        database.update_search(search_id, status="processing")
        event_bus.publish(search_id, "stage", {"stage": "wave1_started", "progress": 10})

        errors: Dict[str, str] = {}
        module_statuses: List[ModuleStatus] = []
        query = query.strip()
        email_seed = query.lower() if target_type == SearchType.EMAIL else ""
        domain_name = (
            email_seed.split("@", 1)[-1].lower()
            if "@" in email_seed
            else (query.lower() if target_type == SearchType.DOMAIN else "")
        )

        gravatar_result = GravatarResult(found=False)
        breaches: list = []
        domain_result = DomainResult(domain=domain_name)
        accounts: list = []
        github_result = GitHubProfile(found=False)
        google_result = GoogleEcosystem(found=False)
        pgp_result = PgpResult(found=False)
        keybase_result = KeybaseResult(found=False)
        pivots: list[DiscoveredPivot] = []
        social_profiles: list[SocialProfile] = []
        professional_result: Optional[ProfessionalProfile] = None
        public_records_result: Optional[PublicRecordsResult] = None
        phone_result: Optional[PhoneResult] = None
        hunter_domain_data: dict = {}
        dork_results: list = []

        def _checkpoint(status: str = "processing", emit_partial: bool = True) -> OsintResults:
            assembled = _assemble_results(
                query=query,
                target_type=target_type,
                email_seed=email_seed,
                gravatar_result=gravatar_result,
                github_result=github_result,
                google_result=google_result,
                pgp_result=pgp_result,
                keybase_result=keybase_result,
                pivots=pivots,
                social_profiles=social_profiles,
                professional_result=professional_result,
                public_records_result=public_records_result,
                phone_result=phone_result,
                breaches=breaches,
                accounts=accounts,
                domain_result=domain_result,
                dork_results=dork_results,
                errors=errors,
                module_statuses=module_statuses,
            )
            payload = json.loads(assembled.model_dump_json())
            database.update_search(search_id, status=status, results=payload)
            if emit_partial:
                event_bus.publish(search_id, "partial_results", payload)
            return assembled

        try:
            # ------------------------------------------------------------------
            # Wave 1 — Seed Gathering
            # ------------------------------------------------------------------
            if target_type == SearchType.EMAIL:
                (
                    gravatar_result,
                    (breaches, xon_error),
                    domain_result,
                    (accounts, holehe_stats),
                    github_result,
                    (google_result, google_error),
                    pgp_result,
                ) = await asyncio.gather(
                    _run_module("gravatar", fetch_gravatar(email_seed), GravatarResult(found=False), errors, wave=1, statuses=module_statuses),
                    _run_module("xposedornot", fetch_breaches(email_seed), ([], None), errors, wave=1, statuses=module_statuses),
                    _run_module("domain", fetch_domain_intel(email_seed), DomainResult(domain=domain_name), errors, wave=1, statuses=module_statuses),
                    _run_module("holehe", check_accounts_with_telemetry(email_seed), ([], {"checked": 0, "found": 0, "rate_limited": 0, "timed_out": 0, "errored": 1}), errors, wave=1, statuses=module_statuses),
                    _run_module("github", fetch_github_profile(email_seed), GitHubProfile(found=False), errors, wave=1, statuses=module_statuses),
                    _run_module("google", fetch_google_ecosystem(email_seed), (GoogleEcosystem(found=False), None), errors, wave=1, statuses=module_statuses),
                    _run_module("pgp", fetch_pgp_profile(email_seed), PgpResult(found=False), errors, wave=1, statuses=module_statuses),
                )
                for st in module_statuses:
                    if st.module == "holehe" and isinstance(holehe_stats, dict):
                        st.detail = (
                            f"checked={holehe_stats.get('checked', 0)} "
                            f"found={holehe_stats.get('found', 0)} "
                            f"rate_limited={holehe_stats.get('rate_limited', 0)} "
                            f"timed_out={holehe_stats.get('timed_out', 0)}"
                        )
                    elif st.module == "xposedornot" and xon_error:
                        st.state = "rate_limited" if xon_error == "rate_limited" else "error"
                        st.detail = str(xon_error)
                    elif st.module == "google" and google_error:
                        st.state = "partial"
                        st.detail = str(google_error)
                if xon_error:
                    errors["xon"] = str(xon_error)
                if google_error:
                    errors["google"] = str(google_error)
                google_result = _resolve_google_result(google_result, accounts)

            elif target_type == SearchType.USERNAME:
                clean_username = query.lstrip("@")
                github_result, keybase_result, social_profiles = await asyncio.gather(
                    _run_module("github", fetch_github_profile(clean_username, SearchType.USERNAME), GitHubProfile(found=False), errors),
                    _run_module("keybase", fetch_keybase_profile(clean_username), KeybaseResult(found=False), errors),
                    _run_module(
                        "social",
                        check_social_profiles([(clean_username, ConfidenceLevel.HIGH, "input.username")]),
                        [],
                        errors,
                    ),
                )

            elif target_type == SearchType.DOMAIN:
                domain_result, hunter_domain_data = await asyncio.gather(
                    _run_module("domain", fetch_domain_intel(f"info@{domain_name}"), DomainResult(domain=domain_name), errors),
                    _run_module("hunter_domain", search_hunter_domain(domain_name), {}, errors),
                )
                if isinstance(hunter_domain_data, dict) and hunter_domain_data:
                    domain_result.organization = hunter_domain_data.get("organization")
                    domain_result.email_pattern = hunter_domain_data.get("email_pattern")
                    domain_result.contacts = [
                        DomainContact.model_validate(c) if isinstance(c, dict) else c
                        for c in (hunter_domain_data.get("contacts") or [])
                    ]

            elif target_type == SearchType.PHONE:
                phone_result = await _run_module(
                    "phone",
                    analyze_phone(query),
                    PhoneResult(raw=query, valid=False),
                    errors,
                )

            # ------------------------------------------------------------------
            # Pivot Extraction + Wave 1 Checkpoint
            # ------------------------------------------------------------------
            pivots = _extract_pivots(
                query=query,
                target_type=target_type,
                gravatar_result=gravatar_result,
                github_result=github_result,
                pgp_result=pgp_result,
                keybase_result=keybase_result,
            )
            if domain_result.contacts:
                extra_pivots: list[DiscoveredPivot] = []
                for contact in domain_result.contacts:
                    c_email = contact.email if hasattr(contact, "email") else contact.get("email")
                    c_first = contact.first_name if hasattr(contact, "first_name") else contact.get("first_name")
                    c_last = contact.last_name if hasattr(contact, "last_name") else contact.get("last_name")
                    if c_email:
                        extra_pivots.append(
                            DiscoveredPivot(
                                pivot_type="email",
                                value=c_email,
                                source="hunter_domain",
                                confidence=ConfidenceLevel.HIGH,
                            )
                        )
                    full = " ".join(p for p in (c_first, c_last) if p).strip()
                    if full:
                        extra_pivots.append(
                            DiscoveredPivot(
                                pivot_type="name",
                                value=full,
                                source="hunter_domain",
                                confidence=ConfidenceLevel.MEDIUM,
                            )
                        )
                pivots = _merge_pivots(pivots, extra_pivots)
            _checkpoint(status="processing", emit_partial=True)
            event_bus.publish(search_id, "stage", {"stage": "pivots_extracted", "progress": 35})
            if pivots:
                event_bus.publish(
                    search_id,
                    "pivot_discovered",
                    {"pivots": [p.model_dump(mode="json") for p in pivots]},
                )

            # Filter out opted-out pivots (defense-in-depth)
            filtered_pivots: list[DiscoveredPivot] = []
            for pv in pivots:
                if await is_opted_out(pv.value):
                    continue
                filtered_pivots.append(pv)
            pivots = filtered_pivots

            # Select Wave 2 targets
            already_checked_social = {query.lstrip("@").lower()} if target_type == SearchType.USERNAME else set()
            username_pivots = [p for p in pivots if p.pivot_type == "username"]
            wave2_social_candidates = [
                (p.value, p.confidence, p.source)
                for p in username_pivots
                if p.value.lower() not in already_checked_social
            ][:3]

            primary_name = next((p.value for p in pivots if p.pivot_type == "name"), None)
            primary_email = email_seed or next((p.value for p in pivots if p.pivot_type == "email"), None)
            top_username = next((p.value for p in username_pivots), None)
            custom_domain = next(
                (p.value for p in pivots if p.pivot_type == "domain" and p.value.lower() not in _FREEMAIL_DOMAINS),
                None,
            )

            gh_fallback_username: Optional[str] = None
            if target_type == SearchType.EMAIL and not (github_result and github_result.found):
                for acc in gravatar_result.accounts:
                    if acc.shortname.lower() == "github" and acc.username:
                        gh_fallback_username = acc.username
                        break

            # ------------------------------------------------------------------
            # Wave 2 — Enrichment Fan-Out (+ Public Records & Professional)
            # ------------------------------------------------------------------
            event_bus.publish(search_id, "stage", {"stage": "wave2_started", "progress": 50})
            dork_params = list(inspect.signature(fetch_dork_results).parameters.values())
            dork_param_names = {p.name for p in dork_params}
            has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in dork_params)
            if len(dork_params) == 1 and not has_varkw:
                dork_coro = fetch_dork_results(primary_email or primary_name or top_username or "")
            else:
                dork_kwargs: dict[str, Any] = {
                    "email": primary_email,
                    "full_name": primary_name,
                    "username": top_username,
                    "domain": custom_domain,
                }
                if has_varkw or "phone" in dork_param_names:
                    dork_kwargs["phone"] = phone_result
                if has_varkw or "domain_scan" in dork_param_names:
                    dork_kwargs["domain_scan"] = target_type == SearchType.DOMAIN
                dork_coro = fetch_dork_results(**dork_kwargs)

            candidate_urls_and_domains: list[str] = []
            if custom_domain:
                candidate_urls_and_domains.append(custom_domain)
            if github_result and github_result.blog:
                candidate_urls_and_domains.append(github_result.blog)
            if gravatar_result and gravatar_result.urls:
                for u_obj in gravatar_result.urls:
                    if isinstance(u_obj, dict) and u_obj.get("value"):
                        candidate_urls_and_domains.append(u_obj["value"])

            company_hint = github_result.company if (github_result and github_result.company) else None
            location_hint = (
                (github_result.location if github_result else None)
                or (gravatar_result.location if gravatar_result else None)
                or (keybase_result.location if keybase_result else None)
            )
            orcid_hint = next(
                (
                    u for u in candidate_urls_and_domains
                    if "orcid.org/" in u.lower()
                ),
                None,
            )

            wave2_tasks: dict[str, Any] = {
                "dorks": _run_module("dorks", dork_coro, [], errors),
            }
            if primary_name or candidate_urls_and_domains or orcid_hint:
                event_bus.publish(search_id, "stage", {"stage": "public_records", "progress": 60})
                wave2_tasks["public_records"] = _run_module(
                    "public_records",
                    run_public_records(
                        full_name=primary_name,
                        domains_and_urls=candidate_urls_and_domains,
                        company_hint=company_hint,
                        domain_hint=custom_domain,
                        orcid_hint=orcid_hint,
                    ),
                    PublicRecordsResult(),
                    errors,
                )
            major_social_handles: set[str] = set()
            for cand_u, _, _ in wave2_social_candidates:
                major_social_handles.add(cand_u.strip().lstrip("@").lower())
            if top_username:
                major_social_handles.add(top_username.strip().lstrip("@").lower())
            if top_username or primary_name:
                wave2_tasks["major_social_serp"] = _run_module(
                    "major_social_serp",
                    fetch_major_social_serp_profiles(
                        username=top_username,
                        full_name=primary_name,
                        known_handles=major_social_handles,
                    ),
                    [],
                    errors,
                )
            if wave2_social_candidates:
                wave2_tasks["social"] = _run_module(
                    "social",
                    check_social_profiles(wave2_social_candidates, domain=custom_domain),
                    [],
                    errors,
                )
            if not (keybase_result and keybase_result.found) and top_username:
                high_user = next(
                    (p.value for p in username_pivots if p.confidence == ConfidenceLevel.HIGH),
                    None,
                )
                if high_user:
                    wave2_tasks["keybase"] = _run_module(
                        "keybase",
                        fetch_keybase_profile(high_user),
                        KeybaseResult(found=False),
                        errors,
                    )
            if gh_fallback_username:
                wave2_tasks["github_fallback"] = _run_module(
                    "github",
                    fetch_github_profile(gh_fallback_username, SearchType.USERNAME),
                    GitHubProfile(found=False),
                    errors,
                )

            wave2_keys = list(wave2_tasks.keys())
            wave2_results = await asyncio.gather(*wave2_tasks.values())
            wave2_map = dict(zip(wave2_keys, wave2_results))

            dork_results = wave2_map.get("dorks", [])
            if "public_records" in wave2_map:
                public_records_result = wave2_map["public_records"]
            if "social" in wave2_map:
                social_profiles = merge_social_profiles(social_profiles, wave2_map["social"])
            if "major_social_serp" in wave2_map:
                social_profiles = merge_social_profiles(social_profiles, wave2_map["major_social_serp"])
            if "keybase" in wave2_map and wave2_map["keybase"].found:
                keybase_result = wave2_map["keybase"]
            if "github_fallback" in wave2_map and wave2_map["github_fallback"].found:
                github_result = wave2_map["github_fallback"]

            # Professional / LinkedIn enrichment (runs on Wave 1 signals + dorks)
            linkedin_urls = [
                sp.url for sp in social_profiles if "linkedin.com/in/" in sp.url.lower()
            ]
            if primary_email or primary_name or dork_results or linkedin_urls:
                event_bus.publish(search_id, "stage", {"stage": "professional_enrichment", "progress": 70})
                ctx = EnrichmentContext(
                    target=query,
                    target_type=target_type,
                    email=primary_email,
                    full_name=primary_name,
                    domain=custom_domain,
                    company_hint=company_hint,
                    location_hint=location_hint,
                    linkedin_urls=linkedin_urls,
                    dorks=[
                        d.model_dump(mode="json") if hasattr(d, "model_dump") else dict(d)
                        for d in dork_results
                    ],
                )
                professional_result = await _run_module(
                    "professional",
                    run_professional_enrichment(ctx),
                    None,
                    errors,
                )

            if "keybase" in wave2_map or "github_fallback" in wave2_map:
                pivots = _merge_pivots(
                    pivots,
                    _extract_pivots(
                        query=query,
                        target_type=target_type,
                        gravatar_result=gravatar_result,
                        github_result=github_result,
                        pgp_result=pgp_result,
                        keybase_result=keybase_result,
                    ),
                )

            pivots, promoted = _promote_corroborated_pivots(
                pivots,
                accounts=accounts,
                social_profiles=social_profiles,
                github_result=github_result,
                keybase_result=keybase_result,
            )
            if promoted:
                event_bus.publish(
                    search_id,
                    "pivot_discovered",
                    {"pivots": [p.model_dump(mode="json") for p in pivots]},
                )

            phase3_pivots = _extract_phase3_pivots(professional_result, public_records_result)
            if phase3_pivots:
                before_keys = {(p.pivot_type, p.value.lower()) for p in pivots}
                pivots = _merge_pivots(pivots, phase3_pivots)
                new_only = [p for p in pivots if (p.pivot_type, p.value.lower()) not in before_keys]
                if new_only:
                    event_bus.publish(
                        search_id,
                        "pivot_discovered",
                        {"pivots": [p.model_dump(mode="json") for p in pivots]},
                    )

            _checkpoint(status="processing", emit_partial=True)

            # ------------------------------------------------------------------
            # Wave 3 — Conditional Maigret Broad Scan (HIGH-confidence handles only)
            # ------------------------------------------------------------------
            if target_type == SearchType.USERNAME:
                auto_handles = [(query.lstrip("@"), ConfidenceLevel.HIGH, "maigret.auto")]
            else:
                high_handles = [
                    p.value
                    for p in pivots
                    if p.pivot_type == "username" and p.confidence == ConfidenceLevel.HIGH
                ][: settings.maigret_max_auto_handles]
                if high_handles:
                    auto_handles = [(h, ConfidenceLevel.HIGH, "maigret.auto") for h in high_handles]
                else:
                    # Fallback: scan top 1 medium-confidence candidate handle (>= 6 chars)
                    # so email searches without Gravatar/GitHub still run broad discovery.
                    fallback_handle = next(
                        (
                            p.value
                            for p in pivots
                            if p.pivot_type == "username"
                            and p.confidence == ConfidenceLevel.MEDIUM
                            and len(p.value) >= 6
                            and p.value.lower() not in _GENERIC_USERNAMES
                        ),
                        None,
                    )
                    auto_handles = (
                        [(fallback_handle, ConfidenceLevel.LOW, "maigret.candidate")]
                        if fallback_handle
                        else []
                    )

            if auto_handles and settings.maigret_enabled and MAIGRET_AVAILABLE:
                event_bus.publish(
                    search_id,
                    "stage",
                    {"stage": "maigret_started", "progress": 80, "handles": [h for h, _, _ in auto_handles]},
                )

                for handle, handle_conf, handle_source in auto_handles:
                    async def _on_maigret_batch(batch_profiles, batch_pivots, _h=handle):
                        nonlocal social_profiles, pivots
                        if batch_profiles:
                            social_profiles = merge_social_profiles(social_profiles, batch_profiles)
                        if batch_pivots:
                            pivots = _merge_pivots(pivots, batch_pivots)
                            event_bus.publish(
                                search_id,
                                "pivot_discovered",
                                {"pivots": [p.model_dump(mode="json") for p in batch_pivots]},
                            )
                        _checkpoint(status="processing", emit_partial=True)

                    await _run_module(
                        f"maigret:{handle}",
                        scan_username_maigret(
                            handle,
                            confidence=handle_conf,
                            source_pivot=handle_source,
                            on_batch=_on_maigret_batch,
                        ),
                        ([], []),
                        errors,
                        wave=3,
                        statuses=module_statuses,
                    )
                    for pv in pivots:
                        if pv.pivot_type == "username" and pv.value.lower() == handle.lower():
                            pv.deep_scanned = True

            # ------------------------------------------------------------------
            # Entity Resolution & Final Persistence
            # ------------------------------------------------------------------
            final_results = _checkpoint(status="processing", emit_partial=False)
            final_results = await resolve_entities(final_results, query, target_type)
            final_payload = json.loads(final_results.model_dump_json())
            database.update_search(search_id, status="completed", results=final_payload)
            event_bus.publish(
                search_id,
                "resolved",
                {
                    "social_profiles": final_payload.get("social_profiles", []),
                    "identity_graph": final_payload.get("identity_graph"),
                },
            )
            event_bus.publish(search_id, "partial_results", final_payload)
            event_bus.complete(search_id, "completed", {"progress": 100})

        except Exception as exc:
            print(f"[Runner] Fatal error for {query}: {exc}")
            database.update_search(search_id, status="failed", error_message=str(exc))
            event_bus.complete(search_id, "failed", {"error": str(exc)})
        finally:
            _current_search_id.reset(sid_token)
            reset_force_refresh(refresh_token)


async def run_pivot_deep_scan(
    search_id: str,
    handle: str,
    *,
    include_maigret: bool = True,
    top_sites: Optional[int] = None,
) -> None:
    """
    Human-in-the-loop Deep Scan on a specific username pivot.
    Runs curated social_service + Maigret and merges findings into the existing search.
    """
    cleaned = handle.strip().lstrip("@")
    active_key = (search_id, cleaned.lower())
    _ACTIVE_DEEP_SCANS.add(active_key)
    lock = _get_search_lock(search_id)

    try:
        event_bus.publish(
            search_id,
            "stage",
            {"stage": "deep_scan_started", "handle": cleaned, "progress": 25},
        )

        async def _merge_and_emit(
            new_profiles: list[SocialProfile],
            new_pivots: list[DiscoveredPivot],
            mark_done: bool = False,
        ) -> None:
            async with lock:
                rec = database.get_search(search_id)
                if not rec:
                    return
                raw = rec.get("results") or {}
                current = OsintResults(**raw) if raw else OsintResults(target=cleaned, target_type=SearchType.USERNAME)

                if new_profiles:
                    current.social_profiles = merge_social_profiles(current.social_profiles, new_profiles)
                    existing_urls = {p.get("url") for p in current.profiles}
                    seen_real = {p.get("url") for p in current.real_photos}
                    for sp in new_profiles:
                        if sp.avatar_url and sp.avatar_url not in seen_real:
                            seen_real.add(sp.avatar_url)
                            current.real_photos.append({"platform": sp.platform, "url": sp.avatar_url})
                            current.photos.append({"platform": sp.platform, "url": sp.avatar_url})
                        if sp.url not in existing_urls:
                            existing_urls.add(sp.url)
                            current.profiles.append({
                                "platform": sp.platform,
                                "avatar_url": sp.avatar_url or "",
                                "name": sp.display_name or sp.username,
                                "username": sp.username,
                                "url": sp.url,
                                "status": f"Found ({sp.confidence.value})",
                                "details": {
                                    "bio": sp.bio,
                                    "followers": sp.followers,
                                    "location": sp.location,
                                    "confidence": sp.confidence.value,
                                    "source_pivot": sp.source_pivot,
                                    "source": sp.source,
                                },
                            })

                if new_pivots:
                    current.pivots = _merge_pivots(current.pivots, new_pivots)
                    event_bus.publish(
                        search_id,
                        "pivot_discovered",
                        {"pivots": [p.model_dump(mode="json") for p in new_pivots]},
                    )

                if mark_done:
                    matched = False
                    for pv in current.pivots:
                        if pv.pivot_type == "username" and pv.value.lower() == cleaned.lower():
                            pv.deep_scanned = True
                            matched = True
                    if not matched:
                        current.pivots.append(
                            DiscoveredPivot(
                                pivot_type="username",
                                value=cleaned,
                                source="manual.deep_scan",
                                confidence=ConfidenceLevel.MEDIUM,
                                deep_scanned=True,
                            )
                        )

                if mark_done:
                    current = await resolve_entities(
                        current,
                        current.target or cleaned,
                        current.target_type,
                    )

                payload = json.loads(current.model_dump_json())
                database.update_search(search_id, status="completed", results=payload)
                if mark_done:
                    event_bus.publish(
                        search_id,
                        "resolved",
                        {
                            "social_profiles": payload.get("social_profiles", []),
                            "identity_graph": payload.get("identity_graph"),
                        },
                    )
                event_bus.publish(search_id, "partial_results", payload)

        # 1. Curated social_service check on the handle
        social_hits = await check_social_profiles(
            [(cleaned, ConfidenceLevel.MEDIUM, "manual.deep_scan")]
        )
        if social_hits:
            await _merge_and_emit(social_hits, [], mark_done=not include_maigret)

        # 2. Maigret broad scan
        if include_maigret and settings.maigret_enabled and MAIGRET_AVAILABLE:
            async def _on_batch(batch_profiles, batch_pivots):
                await _merge_and_emit(batch_profiles, batch_pivots, mark_done=False)

            await scan_username_maigret(
                cleaned,
                top_sites=top_sites,
                confidence=ConfidenceLevel.MEDIUM,
                source_pivot="manual.deep_scan",
                on_batch=_on_batch,
            )

        await _merge_and_emit([], [], mark_done=True)
        event_bus.complete(
            search_id,
            "deep_scan_completed",
            {"handle": cleaned, "progress": 100},
        )
    except Exception as exc:
        print(f"[Runner] Deep scan failed for {cleaned}: {exc}")
        event_bus.complete(
            search_id,
            "failed",
            {"handle": cleaned, "error": str(exc)},
        )
    finally:
        _ACTIVE_DEEP_SCANS.discard(active_key)
