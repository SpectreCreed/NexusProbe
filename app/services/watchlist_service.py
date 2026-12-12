"""
Watchlist Lifecycle, Scheduled Re-Scans & Diff-to-Alert Service (Phase D).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import random
from typing import Any, Dict, Optional
import uuid

from app import database
from app.config import settings
from app.models import OsintResults, SearchType, WatchlistCreateRequest
from app.services import alert_service
from app.services.diff_service import compute_scan_diff
from app.services.provider_context import use_user_providers


class QuotaExceededError(Exception):
    """Raised when user exceeds active watchlist quota."""


def compute_next_run_at(
    cadence: str,
    base_time: Optional[datetime] = None,
    *,
    apply_jitter: bool = True,
) -> datetime:
    now = base_time or datetime.now(timezone.utc)
    if cadence == "daily":
        delta = timedelta(days=1)
    elif cadence == "monthly":
        delta = timedelta(days=30)
    else:
        delta = timedelta(days=7)
    jitter = random.randint(0, max(0, settings.watchlist_jitter_max_seconds)) if apply_jitter else 0
    return now + delta + timedelta(seconds=jitter)


def should_trigger_alert(alert_on: str, diff: Dict[str, Any]) -> bool:
    delta = int(diff.get("risk_delta") or 0)
    added_breaches = len(diff.get("added_breaches") or [])
    added_profiles = len(diff.get("added_profiles") or [])
    removed_profiles = len(diff.get("removed_profiles") or [])
    added_accounts = len(diff.get("added_accounts") or [])
    added_pivots = len(diff.get("added_pivots") or [])
    added_pub = len(diff.get("added_public_records") or [])

    if alert_on == "any_change":
        return any([
            delta != 0, added_breaches, added_profiles, removed_profiles,
            added_accounts, added_pivots, added_pub,
        ])
    if alert_on == "risk_increase":
        return delta > 0 or added_breaches > 0
    # meaningful (default)
    return abs(delta) >= 5 or added_breaches > 0 or added_accounts > 0 or added_profiles > 0


async def create_user_watchlist(user_id: Optional[str], payload: WatchlistCreateRequest) -> Dict[str, Any]:
    uid = database._effective_uid(user_id)
    if database.count_watchlists(uid) >= settings.watchlist_max_per_user:
        raise QuotaExceededError(
            f"Watchlist limit ({settings.watchlist_max_per_user}) reached."
        )

    now = datetime.now(timezone.utc)
    next_run = compute_next_run_at(payload.cadence, now, apply_jitter=True)
    record = {
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "email": payload.target_value if payload.target_type == "email" else None,
        "target_value": payload.target_value.strip(),
        "target_type": payload.target_type,
        "case_id": payload.case_id,
        "cadence": payload.cadence,
        "alert_on": payload.alert_on,
        "last_search_id": payload.last_search_id,
        "last_diff_summary": {},
        "is_active": True,
        "last_checked_at": None,
        "next_run_at": next_run.isoformat(),
        "consecutive_failures": 0,
        "last_error": None,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    return database.create_watchlist(record)


async def execute_watchlist_run(
    watchlist_id: str,
    *,
    triggered_by: str = "cron",
) -> Dict[str, Any]:
    from app.services.osint_runner import run_osint

    wl = database.get_watchlist(watchlist_id)
    if not wl:
        raise ValueError("Watchlist not found.")

    uid = wl["user_id"]
    target_val = wl.get("target_value") or wl.get("email") or ""
    target_type = wl.get("target_type") or "email"
    now = datetime.now(timezone.utc)

    try:
        async with use_user_providers(uid):
            new_rec = database.create_search(None if uid == "guest" else uid, target_val)
            new_sid = new_rec["id"]
            st_enum = SearchType(target_type) if target_type in SearchType._value2member_map_ else SearchType.EMAIL
            await run_osint(new_sid, target_val, target_type=st_enum, force_refresh=True)

        fresh_rec = database.get_search(new_sid)
        if not fresh_rec or fresh_rec.get("status") == "failed":
            raise RuntimeError((fresh_rec or {}).get("error_message") or "Scan failed.")

        prev_sid = wl.get("last_search_id")
        alerted = False
        diff_dict: Dict[str, Any] = {"baseline": True, "risk_delta": 0}

        if prev_sid:
            prev_rec = database.get_search(prev_sid)
            if prev_rec and prev_rec.get("results"):
                older = OsintResults(**(prev_rec.get("results") or {}))
                newer = OsintResults(**(fresh_rec.get("results") or {}))
                diff_obj = compute_scan_diff(older, newer, prev_sid, new_sid)
                diff_dict = diff_obj.model_dump(mode="json")
                if should_trigger_alert(wl.get("alert_on", "meaningful"), diff_dict):
                    await alert_service.dispatch_watchlist_alert(
                        uid, wl, diff_dict, event_type="watchlist.diff"
                    )
                    alerted = True

        next_run = compute_next_run_at(wl.get("cadence", "weekly"), now, apply_jitter=True)
        database.update_watchlist_system(
            watchlist_id,
            {
                "last_search_id": new_sid,
                "last_checked_at": now.isoformat(),
                "last_diff_summary": {
                    "risk_delta": diff_dict.get("risk_delta", 0),
                    "added_breaches": len(diff_dict.get("added_breaches") or []),
                    "added_profiles": len(diff_dict.get("added_profiles") or []),
                    "baseline": bool(diff_dict.get("baseline", False)),
                },
                "next_run_at": next_run.isoformat(),
                "consecutive_failures": 0,
                "last_error": None,
            },
        )
        return {
            "watchlist_id": watchlist_id,
            "search_id": new_sid,
            "alerted": alerted,
            "diff": diff_dict,
        }
    except Exception as exc:
        failures = int(wl.get("consecutive_failures") or 0) + 1
        paused = failures >= settings.watchlist_max_consecutive_failures
        backoff_run = (now + timedelta(minutes=30 * failures)).isoformat()
        database.update_watchlist_system(
            watchlist_id,
            {
                "consecutive_failures": failures,
                "last_error": str(exc)[:400],
                "is_active": not paused,
                "next_run_at": backoff_run,
            },
        )
        if paused:
            await alert_service.dispatch_watchlist_alert(
                uid,
                wl,
                {"reason": "auto_paused", "failures": failures, "last_error": str(exc)[:300]},
                event_type="watchlist.paused",
            )
        raise


async def run_due_watchlists(limit: Optional[int] = None) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    due = database.get_due_watchlists(now_iso, limit=limit or settings.watchlist_cron_batch_size)
    sem = asyncio.Semaphore(max(1, settings.watchlist_concurrency))
    processed = succeeded = failed = alerted = 0

    async def _run_one(wl: Dict[str, Any]) -> None:
        nonlocal processed, succeeded, failed, alerted
        async with sem:
            processed += 1
            try:
                res = await execute_watchlist_run(wl["id"], triggered_by="cron")
                succeeded += 1
                if res.get("alerted"):
                    alerted += 1
            except Exception:
                failed += 1

    await asyncio.gather(*(_run_one(w) for w in due))
    return {"processed": processed, "succeeded": succeeded, "failed": failed, "alerted": alerted}
