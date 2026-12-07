"""
JSON Bulk Investigation Service (Phase 5).
Supports mixed target types (email, phone, domain, username, name) with
auto-detection, concurrency-capped async execution (Semaphore(3)),
and JSON / CSV export.
"""
from __future__ import annotations

import asyncio
import csv
from datetime import datetime, timezone
import io
import json
import re
from typing import Optional
import uuid

import phonenumbers

from app import database
from app.models import (
    BulkBatchResponse,
    BulkItemStatus,
    BulkTargetInput,
    SearchCreate,
    SearchType,
)
from app.services.optout import is_opted_out
from app.services.osint_runner import run_osint

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
_PHONE_RE = re.compile(r"^[\+\d][\d\s\-\(\)\.]{6,}$")
_DOMAIN_RE = re.compile(r"^[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+$")

_BULK_BATCHES: dict[str, dict] = {}


def detect_target_type(value: str) -> SearchType:
    raw = value.strip()
    if _EMAIL_RE.match(raw):
        return SearchType.EMAIL
    if _PHONE_RE.match(raw):
        for reg in (None, "US"):
            try:
                parsed = phonenumbers.parse(raw, reg)
                if phonenumbers.is_valid_number(parsed):
                    return SearchType.PHONE
            except Exception:
                continue
    if not raw.startswith("@") and " " not in raw and _DOMAIN_RE.match(raw):
        return SearchType.DOMAIN
    if raw.startswith("@") or " " not in raw:
        return SearchType.USERNAME
    return SearchType.NAME


def create_bulk_batch(
    targets: list[BulkTargetInput],
    *,
    user_id: Optional[str] = None,
    force_refresh: bool = False,
) -> BulkBatchResponse:
    batch_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    seen: set[tuple[str, str]] = set()
    items: list[BulkItemStatus] = []

    for entry in targets[:100]:
        raw_val = entry.target.strip()
        if not raw_val:
            continue
        raw_type = (entry.target_type or "auto").strip().lower()
        resolved_type = (
            detect_target_type(raw_val)
            if raw_type in ("", "auto")
            else SearchType(raw_type)
        )
        dedup_key = (resolved_type.value, raw_val.lower())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        items.append(
            BulkItemStatus(
                target=raw_val,
                target_type=resolved_type.value,
                status="queued",
            )
        )

    batch = BulkBatchResponse(
        batch_id=batch_id,
        status="queued" if items else "completed",
        total=len(items),
        completed=0,
        failed=0,
        created_at=created_at,
        items=items,
    )
    _BULK_BATCHES[batch_id] = {
        "user_id": user_id,
        "force_refresh": force_refresh,
        "batch": batch,
    }
    return batch


def get_bulk_batch(batch_id: str) -> Optional[BulkBatchResponse]:
    entry = _BULK_BATCHES.get(batch_id)
    return entry["batch"] if entry else None


async def run_bulk_batch(batch_id: str) -> None:
    entry = _BULK_BATCHES.get(batch_id)
    if not entry:
        return
    batch: BulkBatchResponse = entry["batch"]
    user_id: Optional[str] = entry["user_id"]
    force_refresh: bool = entry["force_refresh"]

    if not batch.items:
        batch.status = "completed"
        return

    batch.status = "processing"
    sem = asyncio.Semaphore(3)

    async def _run_item(item: BulkItemStatus) -> None:
        async with sem:
            item.status = "running"
            try:
                t_type = SearchType(item.target_type)
                validated = SearchCreate(
                    query=item.target,
                    target_type=t_type,
                    force_refresh=force_refresh,
                )
                norm_target = validated.query or item.target
                if await is_opted_out(norm_target):
                    raise ValueError("Target has opted out of searches.")

                display_label = f"@{norm_target}" if t_type == SearchType.USERNAME else norm_target
                rec = database.create_search(user_id=user_id, email=display_label)
                item.search_id = rec["id"]

                await run_osint(rec["id"], norm_target, t_type, force_refresh=force_refresh)

                updated = database.get_search(rec["id"]) or {}
                res = updated.get("results") or {}
                if updated.get("status") == "failed":
                    item.status = "failed"
                    item.error = updated.get("error_message") or "Scan failed"
                    batch.failed += 1
                else:
                    item.status = "completed"
                    item.risk_score = (res.get("risk") or {}).get("score")
                    socials = res.get("social_profiles") or []
                    item.verified_profiles_count = len([s for s in socials if s.get("bucket") == "verified"])
                    item.breaches_count = int(res.get("breach_count") or len(res.get("breaches") or []))
                    batch.completed += 1
            except Exception as exc:
                item.status = "failed"
                item.error = str(exc)
                batch.failed += 1

    await asyncio.gather(*(_run_item(it) for it in batch.items), return_exceptions=True)
    batch.status = "completed"


def export_bulk_batch_json(batch_id: str) -> Optional[str]:
    batch = get_bulk_batch(batch_id)
    if not batch:
        return None
    enriched_items = []
    for item in batch.items:
        rec = database.get_search(item.search_id) if item.search_id else None
        enriched_items.append({
            **item.model_dump(mode="json"),
            "results": rec.get("results") if rec else None,
        })
    return json.dumps(
        {
            "batch_id": batch.batch_id,
            "status": batch.status,
            "total": batch.total,
            "completed": batch.completed,
            "failed": batch.failed,
            "items": enriched_items,
        },
        indent=2,
        default=str,
    )


def export_bulk_batch_csv(batch_id: str) -> Optional[str]:
    batch = get_bulk_batch(batch_id)
    if not batch:
        return None
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "target",
        "target_type",
        "status",
        "risk_score",
        "verified_profiles",
        "breaches",
        "pivots",
        "search_id",
        "error",
    ])
    for item in batch.items:
        rec = database.get_search(item.search_id) if item.search_id else None
        pivots_count = len(((rec or {}).get("results") or {}).get("pivots") or [])
        writer.writerow([
            item.target,
            item.target_type,
            item.status,
            item.risk_score if item.risk_score is not None else "",
            item.verified_profiles_count,
            item.breaches_count,
            pivots_count,
            item.search_id or "",
            item.error or "",
        ])
    return buf.getvalue()
