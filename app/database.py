"""
Supabase client wrapper. Falls back to in-memory storage when Supabase is not configured
so the app runs fully standalone without any external dependencies.
"""
from __future__ import annotations

import uuid
import json
from datetime import datetime, timezone
from typing import Optional, Any, Dict, List

from app.config import settings

# ---------------------------------------------------------------------------
# In-memory fallback store (used when Supabase is not configured)
# ---------------------------------------------------------------------------
_memory_store: Dict[str, List[Dict]] = {
    "searches": [],
    "profiles": [],
    "reports": [],
    "watchlists": [],
    "batches": [],  # Phase 2: bulk CSV scan batches
    "background_jobs": [],  # Phase A: persistent ARQ/background jobs
    "cases": [],  # Phase B: analyst case workspaces
    "case_searches": [],  # Phase B: case <-> search links
    "case_notes": [],  # Phase B: case markdown notes
    "geocode_cache": {},  # Phase B: query_key -> entry dict
    "optout_requests": {},  # Phase C: request_id -> dict
    "remediation_items": {},  # Phase C: item_id -> dict
    "shared_reports": {},  # Phase C: share_id -> dict
    "report_branding": {},  # Phase C: user_id -> dict
    "alert_channels": {},  # Phase D: channel_id -> dict
    "alert_deliveries": [],  # Phase D: delivery log dicts
    "api_keys": {},  # Phase D: key_id -> dict
    "user_provider_keys": {},  # Phase D: (user_id, provider) -> dict
}

_supabase_client = None


def get_supabase():
    """Return a Supabase client (lazy-initialised). Prefers service_role_key for backend writes."""
    global _supabase_client
    if _supabase_client is None and settings.has_supabase:
        try:
            from supabase import create_client
            key = settings.supabase_service_role_key or settings.supabase_key
            _supabase_client = create_client(settings.supabase_url, key)
        except Exception as exc:
            print(f"[DB] Supabase init failed: {exc}. Using in-memory store.")
    return _supabase_client


# ---------------------------------------------------------------------------
# Search helpers
# ---------------------------------------------------------------------------

def create_search(user_id: Optional[str], email: str) -> Dict:
    """Insert a new search record and return it."""
    record = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "email": email,
        "status": "pending",
        "error_message": None,
        "results": {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("searches").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_search failed: {exc}")
    # Fallback
    _memory_store["searches"].append(record)
    return record


def get_search(search_id: str) -> Optional[Dict]:
    """Fetch a single search record by ID."""
    client = get_supabase()
    if client:
        try:
            resp = client.table("searches").select("*").eq("id", search_id).single().execute()
            return resp.data
        except Exception as exc:
            print(f"[DB] get_search failed: {exc}")
    # Fallback
    return next((s for s in _memory_store["searches"] if s["id"] == search_id), None)


def update_search(search_id: str, **kwargs) -> Optional[Dict]:
    """Update fields on a search record."""
    client = get_supabase()
    if client:
        try:
            resp = client.table("searches").update(kwargs).eq("id", search_id).execute()
            if resp.data:
                return resp.data[0]
            print(
                f"[DB] update_search returned 0 rows for {search_id} "
                "(check Supabase RLS UPDATE policy or SUPABASE_SERVICE_ROLE_KEY)."
            )
        except Exception as exc:
            print(f"[DB] update_search failed: {exc}")
    # Fallback
    for record in _memory_store["searches"]:
        if record["id"] == search_id:
            record.update(kwargs)
            return record
    return None


def get_user_searches(user_id: str, limit: int = 50) -> List[Dict]:
    """Fetch recent searches for a user."""
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("searches")
                .select("id, email, status, created_at")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] get_user_searches failed: {exc}")
    # Fallback
    user_records = [s for s in _memory_store["searches"] if s.get("user_id") == user_id]
    user_records.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return user_records[:limit]


def get_all_searches(limit: int = 50) -> List[Dict]:
    """Fetch recent searches (guest mode — no user filter)."""
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("searches")
                .select("id, email, status, created_at")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] get_all_searches failed: {exc}")
    return sorted(
        _memory_store["searches"],
        key=lambda x: x.get("created_at", ""),
        reverse=True,
    )[:limit]


# ---------------------------------------------------------------------------
# Batch helpers (Phase 2 — bulk CSV processing)
# ---------------------------------------------------------------------------

def create_batch(search_ids: List[str], emails: List[str]) -> Dict:
    """Create a new batch record grouping multiple search IDs."""
    record = {
        "id": str(uuid.uuid4()),
        "search_ids": search_ids,
        "emails": emails,
        "status": "processing",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _memory_store["batches"].append(record)
    return record


def get_batch(batch_id: str) -> Optional[Dict]:
    """Fetch a batch record by ID."""
    return next((b for b in _memory_store["batches"] if b["id"] == batch_id), None)


def update_batch(batch_id: str, **kwargs) -> Optional[Dict]:
    """Update fields on a batch record."""
    for record in _memory_store["batches"]:
        if record["id"] == batch_id:
            record.update(kwargs)
            return record
    return None


# ---------------------------------------------------------------------------
# Background Jobs helpers (Phase A — ARQ / async job tracking)
# ---------------------------------------------------------------------------

async def create_background_job(
    user_id: Optional[str],
    job_type: str,
    payload: Dict[str, Any],
    progress_total: int = 0,
) -> Dict:
    """Create a persistent background job record (Supabase or in-memory fallback)."""
    record = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "job_type": job_type,
        "status": "queued",
        "progress_current": 0,
        "progress_total": progress_total,
        "payload": payload,
        "result_ref": None,
        "error_message": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "started_at": None,
        "completed_at": None,
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("background_jobs").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_background_job failed: {exc}")
    _memory_store["background_jobs"].append(record)
    return record


async def update_background_job(job_id: str, **kwargs) -> Optional[Dict]:
    """Update status/progress fields on a background job."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if kwargs.get("status") == "running" and "started_at" not in kwargs:
        kwargs["started_at"] = now_iso
    if kwargs.get("status") in ("completed", "failed", "cancelled") and "completed_at" not in kwargs:
        kwargs["completed_at"] = now_iso

    client = get_supabase()
    if client:
        try:
            resp = client.table("background_jobs").update(kwargs).eq("id", job_id).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_background_job failed: {exc}")
    for record in _memory_store["background_jobs"]:
        if record["id"] == job_id:
            record.update(kwargs)
            return record
    return None


async def get_background_job(job_id: str) -> Optional[Dict]:
    """Fetch a single background job by ID."""
    client = get_supabase()
    if client:
        try:
            resp = client.table("background_jobs").select("*").eq("id", job_id).single().execute()
            return resp.data
        except Exception as exc:
            print(f"[DB] get_background_job failed: {exc}")
    return next((j for j in _memory_store["background_jobs"] if j["id"] == job_id), None)


async def list_background_jobs(user_id: Optional[str] = None, limit: int = 50) -> List[Dict]:
    """List recent background jobs, optionally scoped to user_id."""
    client = get_supabase()
    if client:
        try:
            q = client.table("background_jobs").select("*")
            if user_id:
                q = q.eq("user_id", user_id)
            resp = q.order("created_at", desc=True).limit(limit).execute()
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_background_jobs failed: {exc}")
    jobs = _memory_store["background_jobs"]
    if user_id:
        jobs = [j for j in jobs if j.get("user_id") == user_id]
    return sorted(jobs, key=lambda x: x.get("created_at", ""), reverse=True)[:limit]


# ---------------------------------------------------------------------------
# Phase B: Cases, Case Searches, Case Notes & Geocode Cache helpers
# ---------------------------------------------------------------------------

def _can_access_record(record_user_id: Optional[str], request_user_id: Optional[str]) -> bool:
    if record_user_id is None:
        return True
    if request_user_id is None:
        return False
    return str(record_user_id) == str(request_user_id)


def create_case(user_id: Optional[str], data: Dict[str, Any]) -> Dict:
    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "title": data.get("title", "Untitled Case"),
        "description": data.get("description", ""),
        "status": data.get("status", "open"),
        "priority": data.get("priority", "medium"),
        "tags": data.get("tags", []),
        "metadata": data.get("metadata", {}),
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("cases").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_case failed: {exc}")
    _memory_store["cases"].append(record)
    return record


def list_cases(
    user_id: Optional[str],
    status: Optional[str] = None,
    q: Optional[str] = None,
) -> List[Dict]:
    rows: Optional[List[Dict]] = None
    client = get_supabase()
    if client:
        try:
            query = client.table("cases").select("*")
            if user_id:
                query = query.or_(f"user_id.eq.{user_id},user_id.is.null")
            else:
                query = query.is_("user_id", "null")
            if status and status != "all":
                query = query.eq("status", status)
            resp = query.order("updated_at", desc=True).execute()
            rows = resp.data or []
        except Exception as exc:
            print(f"[DB] list_cases failed: {exc}")

    if rows is None:
        rows = [c for c in _memory_store["cases"] if _can_access_record(c.get("user_id"), user_id)]
        if status and status != "all":
            rows = [c for c in rows if c.get("status") == status]
        rows.sort(key=lambda x: x.get("updated_at", ""), reverse=True)

    if q and q.strip():
        ql = q.strip().lower()
        rows = [
            c for c in rows
            if ql in (c.get("title") or "").lower()
            or ql in (c.get("description") or "").lower()
            or any(ql in str(t).lower() for t in (c.get("tags") or []))
        ]

    # Enrich counts
    out = []
    for c in rows:
        cid = c["id"]
        s_count = len(get_case_search_links(cid))
        n_count = len(list_case_notes(cid, user_id))
        out.append({**c, "search_count": s_count, "note_count": n_count})
    return out


def get_case(case_id: str, user_id: Optional[str]) -> Optional[Dict]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("cases").select("*").eq("id", case_id).single().execute()
            rec = resp.data
            if rec and _can_access_record(rec.get("user_id"), user_id):
                return rec
            return None
        except Exception as exc:
            print(f"[DB] get_case failed: {exc}")
    rec = next((c for c in _memory_store["cases"] if c["id"] == case_id), None)
    if rec and _can_access_record(rec.get("user_id"), user_id):
        return rec
    return None


def update_case(case_id: str, user_id: Optional[str], updates: Dict[str, Any]) -> Optional[Dict]:
    existing = get_case(case_id, user_id)
    if not existing:
        return None
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            resp = client.table("cases").update(clean).eq("id", case_id).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_case failed: {exc}")
    for c in _memory_store["cases"]:
        if c["id"] == case_id:
            c.update(clean)
            return c
    return None


def delete_case(case_id: str, user_id: Optional[str]) -> bool:
    existing = get_case(case_id, user_id)
    if not existing:
        return False
    client = get_supabase()
    if client:
        try:
            client.table("cases").delete().eq("id", case_id).execute()
            return True
        except Exception as exc:
            print(f"[DB] delete_case failed: {exc}")
    _memory_store["cases"] = [c for c in _memory_store["cases"] if c["id"] != case_id]
    _memory_store["case_searches"] = [cs for cs in _memory_store["case_searches"] if cs["case_id"] != case_id]
    _memory_store["case_notes"] = [cn for cn in _memory_store["case_notes"] if cn["case_id"] != case_id]
    return True


def get_case_search_links(case_id: str) -> List[Dict]:
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("case_searches")
                .select("*")
                .eq("case_id", case_id)
                .order("added_at", desc=True)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] get_case_search_links failed: {exc}")
    links = [cs for cs in _memory_store["case_searches"] if cs["case_id"] == case_id]
    links.sort(key=lambda x: x.get("added_at", ""), reverse=True)
    return links


def attach_search_to_case(
    case_id: str, search_id: str, user_id: Optional[str], notes: str = ""
) -> Optional[Dict]:
    if not get_case(case_id, user_id):
        return None
    record = {
        "case_id": case_id,
        "search_id": search_id,
        "added_by": user_id,
        "notes": notes,
        "added_at": datetime.now(timezone.utc).isoformat(),
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("case_searches").upsert(record, on_conflict="case_id,search_id").execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] attach_search_to_case failed: {exc}")
    for cs in _memory_store["case_searches"]:
        if cs["case_id"] == case_id and cs["search_id"] == search_id:
            cs.update(record)
            return cs
    _memory_store["case_searches"].append(record)
    return record


def detach_search_from_case(case_id: str, search_id: str, user_id: Optional[str]) -> bool:
    if not get_case(case_id, user_id):
        return False
    client = get_supabase()
    if client:
        try:
            client.table("case_searches").delete().eq("case_id", case_id).eq("search_id", search_id).execute()
            return True
        except Exception as exc:
            print(f"[DB] detach_search_from_case failed: {exc}")
    before = len(_memory_store["case_searches"])
    _memory_store["case_searches"] = [
        cs for cs in _memory_store["case_searches"]
        if not (cs["case_id"] == case_id and cs["search_id"] == search_id)
    ]
    return len(_memory_store["case_searches"]) < before


def get_case_searches(case_id: str, user_id: Optional[str]) -> List[Dict]:
    if not get_case(case_id, user_id):
        return []
    links = get_case_search_links(case_id)
    out = []
    for lk in links:
        s = get_search(lk["search_id"])
        if s:
            out.append({**s, "case_notes": lk.get("notes", ""), "added_at": lk.get("added_at")})
    return out


def get_cases_for_search(search_id: str, user_id: Optional[str]) -> List[Dict]:
    client = get_supabase()
    case_ids: List[str] = []
    if client:
        try:
            resp = client.table("case_searches").select("case_id").eq("search_id", search_id).execute()
            case_ids = [r["case_id"] for r in (resp.data or [])]
        except Exception as exc:
            print(f"[DB] get_cases_for_search failed: {exc}")
    else:
        case_ids = [cs["case_id"] for cs in _memory_store["case_searches"] if cs["search_id"] == search_id]
    cases = []
    for cid in case_ids:
        c = get_case(cid, user_id)
        if c:
            cases.append(c)
    return cases


def list_case_notes(case_id: str, user_id: Optional[str]) -> List[Dict]:
    if not get_case(case_id, user_id):
        return []
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("case_notes")
                .select("*")
                .eq("case_id", case_id)
                .order("pinned", desc=True)
                .order("updated_at", desc=True)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_case_notes failed: {exc}")
    notes = [n for n in _memory_store["case_notes"] if n["case_id"] == case_id]
    notes.sort(key=lambda x: (bool(x.get("pinned")), x.get("updated_at", "")), reverse=True)
    return notes


def create_case_note(case_id: str, user_id: Optional[str], data: Dict[str, Any]) -> Optional[Dict]:
    if not get_case(case_id, user_id):
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "id": str(uuid.uuid4()),
        "case_id": case_id,
        "user_id": user_id,
        "title": data.get("title", "Analyst Note"),
        "content": data.get("content", ""),
        "pinned": bool(data.get("pinned", False)),
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("case_notes").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_case_note failed: {exc}")
    _memory_store["case_notes"].append(record)
    return record


def update_case_note(
    case_id: str, note_id: str, user_id: Optional[str], updates: Dict[str, Any]
) -> Optional[Dict]:
    if not get_case(case_id, user_id):
        return None
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("case_notes")
                .update(clean)
                .eq("id", note_id)
                .eq("case_id", case_id)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_case_note failed: {exc}")
    for n in _memory_store["case_notes"]:
        if n["id"] == note_id and n["case_id"] == case_id:
            n.update(clean)
            return n
    return None


def delete_case_note(case_id: str, note_id: str, user_id: Optional[str]) -> bool:
    if not get_case(case_id, user_id):
        return False
    client = get_supabase()
    if client:
        try:
            client.table("case_notes").delete().eq("id", note_id).eq("case_id", case_id).execute()
            return True
        except Exception as exc:
            print(f"[DB] delete_case_note failed: {exc}")
    before = len(_memory_store["case_notes"])
    _memory_store["case_notes"] = [
        n for n in _memory_store["case_notes"] if not (n["id"] == note_id and n["case_id"] == case_id)
    ]
    return len(_memory_store["case_notes"]) < before


def get_geocode_cache(query_key: str) -> Optional[Dict]:
    now_iso = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("geocode_cache")
                .select("*")
                .eq("query_key", query_key)
                .gt("expires_at", now_iso)
                .limit(1)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] get_geocode_cache failed: {exc}")
    entry = _memory_store["geocode_cache"].get(query_key)
    if entry and entry.get("expires_at", "") > now_iso:
        return entry
    return None


def set_geocode_cache(entry: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("geocode_cache").upsert(entry, on_conflict="query_key").execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] set_geocode_cache failed: {exc}")
    _memory_store["geocode_cache"][entry["query_key"]] = entry
    return entry


# ---------------------------------------------------------------------------
# Phase C: Opt-Out Requests, Remediation Items, Shared Reports & Branding
# ---------------------------------------------------------------------------

def _effective_uid(user_id: Optional[str]) -> str:
    return str(user_id) if user_id else "guest"


def create_optout_request(record: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("optout_requests").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_optout_request failed: {exc}")
    _memory_store["optout_requests"][record["id"]] = record
    return record


def get_optout_request(request_id: str) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("optout_requests").select("*").eq("id", request_id).single().execute()
            return resp.data
        except Exception as exc:
            print(f"[DB] get_optout_request failed: {exc}")
    return _memory_store["optout_requests"].get(request_id)


def update_optout_request(request_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("optout_requests").update(updates).eq("id", request_id).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_optout_request failed: {exc}")
    rec = _memory_store["optout_requests"].get(request_id)
    if rec:
        rec.update(updates)
        return rec
    return None


def list_remediation_items(user_id: Optional[str], search_id: str) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("remediation_items")
                .select("*")
                .eq("search_id", search_id)
                .eq("user_id", uid)
                .order("impact_points", desc=True)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_remediation_items failed: {exc}")
    items = [
        it for it in _memory_store["remediation_items"].values()
        if it["search_id"] == search_id and it["user_id"] == uid
    ]
    items.sort(key=lambda x: x.get("impact_points", 0), reverse=True)
    return items


def upsert_remediation_items(
    user_id: Optional[str], search_id: str, items: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    existing = {it["rule_key"]: it for it in list_remediation_items(user_id, search_id)}
    now_iso = datetime.now(timezone.utc).isoformat()
    to_save: List[Dict[str, Any]] = []

    for item in items:
        rkey = item["rule_key"]
        prev = existing.get(rkey)
        row = {
            "id": prev["id"] if prev else str(uuid.uuid4()),
            "user_id": uid,
            "search_id": search_id,
            "rule_key": rkey,
            "category": item["category"],
            "severity": item["severity"],
            "title": item["title"],
            "description": item["description"],
            "action_url": item.get("action_url"),
            "steps": item.get("steps", []),
            "impact_points": int(item.get("impact_points", 10)),
            "status": prev["status"] if prev else item.get("status", "todo"),
            "source_module": item.get("source_module"),
            "completed_at": prev.get("completed_at") if prev else None,
            "created_at": prev["created_at"] if prev else now_iso,
            "updated_at": now_iso,
        }
        to_save.append(row)

    client = get_supabase()
    if client and to_save:
        try:
            resp = (
                client.table("remediation_items")
                .upsert(to_save, on_conflict="search_id,rule_key")
                .execute()
            )
            if resp.data:
                return resp.data
        except Exception as exc:
            print(f"[DB] upsert_remediation_items failed: {exc}")

    for row in to_save:
        _memory_store["remediation_items"][row["id"]] = row
    return list_remediation_items(user_id, search_id)


def update_remediation_item_status(
    user_id: Optional[str], item_id: str, status: str
) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    updates = {
        "status": status,
        "completed_at": now_iso if status == "done" else None,
        "updated_at": now_iso,
    }
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("remediation_items")
                .update(updates)
                .eq("id", item_id)
                .eq("user_id", uid)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_remediation_item_status failed: {exc}")

    rec = _memory_store["remediation_items"].get(item_id)
    if rec and rec.get("user_id") == uid:
        rec.update(updates)
        return rec
    return None


def create_shared_report(record: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("shared_reports").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_shared_report failed: {exc}")
    _memory_store["shared_reports"][record["id"]] = record
    return record


def list_shared_reports(
    user_id: Optional[str],
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            q = client.table("shared_reports").select("*").eq("user_id", uid)
            if resource_type:
                q = q.eq("resource_type", resource_type)
            if resource_id:
                q = q.eq("resource_id", resource_id)
            resp = q.order("created_at", desc=True).execute()
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_shared_reports failed: {exc}")

    rows = [s for s in _memory_store["shared_reports"].values() if s.get("user_id") == uid]
    if resource_type:
        rows = [s for s in rows if s.get("resource_type") == resource_type]
    if resource_id:
        rows = [s for s in rows if s.get("resource_id") == resource_id]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows


def revoke_shared_report(user_id: Optional[str], share_id: str) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("shared_reports")
                .update({"revoked_at": now_iso})
                .eq("id", share_id)
                .eq("user_id", uid)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] revoke_shared_report failed: {exc}")

    rec = _memory_store["shared_reports"].get(share_id)
    if rec and rec.get("user_id") == uid:
        rec["revoked_at"] = now_iso
        return rec
    return None


def get_shared_report_by_token_hash(token_hash: str) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("shared_reports")
                .select("*")
                .eq("token_hash", token_hash)
                .limit(1)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] get_shared_report_by_token_hash failed: {exc}")
    return next(
        (s for s in _memory_store["shared_reports"].values() if s.get("token_hash") == token_hash),
        None,
    )


def increment_shared_report_views(share_id: str) -> Optional[Dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            cur = client.table("shared_reports").select("view_count").eq("id", share_id).single().execute()
            next_count = int((cur.data or {}).get("view_count", 0)) + 1
            resp = (
                client.table("shared_reports")
                .update({"view_count": next_count, "last_accessed_at": now_iso})
                .eq("id", share_id)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] increment_shared_report_views failed: {exc}")

    rec = _memory_store["shared_reports"].get(share_id)
    if rec:
        rec["view_count"] = int(rec.get("view_count", 0)) + 1
        rec["last_accessed_at"] = now_iso
        return rec
    return None


def get_report_branding(user_id: Optional[str]) -> Dict[str, Any]:
    uid = _effective_uid(user_id)
    default = {
        "user_id": uid,
        "org_name": "NexusProbe Intelligence",
        "logo_url": None,
        "primary_color": "#0F172A",
        "default_tlp": "TLP:AMBER",
        "footer_text": "Confidential — Generated by NexusProbe OSINT Platform",
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("report_branding").select("*").eq("user_id", uid).limit(1).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] get_report_branding failed: {exc}")
    return _memory_store["report_branding"].get(uid, default)


def upsert_report_branding(user_id: Optional[str], config: Dict[str, Any]) -> Dict[str, Any]:
    uid = _effective_uid(user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    row = {
        "user_id": uid,
        "org_name": config.get("org_name", "NexusProbe Intelligence"),
        "logo_url": config.get("logo_url"),
        "primary_color": config.get("primary_color", "#0F172A"),
        "default_tlp": config.get("default_tlp", "TLP:AMBER"),
        "footer_text": config.get("footer_text", "Confidential — Generated by NexusProbe OSINT Platform"),
        "updated_at": now_iso,
    }
    client = get_supabase()
    if client:
        try:
            resp = client.table("report_branding").upsert(row, on_conflict="user_id").execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] upsert_report_branding failed: {exc}")
    _memory_store["report_branding"][uid] = row
    return row


# ---------------------------------------------------------------------------
# Phase D: Watchlists, Alert Channels, Deliveries, API Keys & BYOK
# ---------------------------------------------------------------------------

def list_watchlists(user_id: Optional[str]) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("watchlists")
                .select("*")
                .eq("user_id", uid)
                .order("created_at", desc=True)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_watchlists failed: {exc}")
    rows = [w for w in _memory_store["watchlists"] if w.get("user_id") == uid]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows


def count_watchlists(user_id: Optional[str]) -> int:
    return len(list_watchlists(user_id))


def get_watchlist(watchlist_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            q = client.table("watchlists").select("*").eq("id", watchlist_id)
            if user_id is not None:
                q = q.eq("user_id", _effective_uid(user_id))
            resp = q.limit(1).execute()
            if resp.data:
                return resp.data[0]
            return None
        except Exception as exc:
            print(f"[DB] get_watchlist failed: {exc}")
    for w in _memory_store["watchlists"]:
        if w["id"] == watchlist_id:
            if user_id is not None and w.get("user_id") != _effective_uid(user_id):
                return None
            return w
    return None


def create_watchlist(record: Dict[str, Any]) -> Dict[str, Any]:
    uid = _effective_uid(record.get("user_id"))
    tval = str(record.get("target_value") or "").strip().lower()
    ttype = str(record.get("target_type") or "email")
    for existing in list_watchlists(uid):
        if (
            existing.get("target_type") == ttype
            and str(existing.get("target_value") or "").strip().lower() == tval
        ):
            raise ValueError("Target is already on your watchlist.")

    client = get_supabase()
    if client:
        try:
            resp = client.table("watchlists").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            if "duplicate" in str(exc).lower() or "23505" in str(exc):
                raise ValueError("Target is already on your watchlist.")
            print(f"[DB] create_watchlist failed: {exc}")
    _memory_store["watchlists"].append(record)
    return record


def update_watchlist(
    watchlist_id: str, user_id: Optional[str], patch: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    patch = {**patch, "updated_at": datetime.now(timezone.utc).isoformat()}
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("watchlists")
                .update(patch)
                .eq("id", watchlist_id)
                .eq("user_id", uid)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_watchlist failed: {exc}")
    for w in _memory_store["watchlists"]:
        if w["id"] == watchlist_id and w.get("user_id") == uid:
            w.update(patch)
            return w
    return None


def update_watchlist_system(watchlist_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    patch = {**patch, "updated_at": datetime.now(timezone.utc).isoformat()}
    client = get_supabase()
    if client:
        try:
            resp = client.table("watchlists").update(patch).eq("id", watchlist_id).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_watchlist_system failed: {exc}")
    for w in _memory_store["watchlists"]:
        if w["id"] == watchlist_id:
            w.update(patch)
            return w
    return None


def delete_watchlist(watchlist_id: str, user_id: Optional[str]) -> bool:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("watchlists")
                .delete()
                .eq("id", watchlist_id)
                .eq("user_id", uid)
                .execute()
            )
            return bool(resp.data)
        except Exception as exc:
            print(f"[DB] delete_watchlist failed: {exc}")
    before = len(_memory_store["watchlists"])
    _memory_store["watchlists"] = [
        w for w in _memory_store["watchlists"]
        if not (w["id"] == watchlist_id and w.get("user_id") == uid)
    ]
    return len(_memory_store["watchlists"]) < before


def get_due_watchlists(now_iso: str, limit: int = 25) -> List[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("watchlists")
                .select("*")
                .eq("is_active", True)
                .lte("next_run_at", now_iso)
                .order("next_run_at", desc=False)
                .limit(limit)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] get_due_watchlists failed: {exc}")
    due = [
        w for w in _memory_store["watchlists"]
        if w.get("is_active", True) and str(w.get("next_run_at") or "") <= now_iso
    ]
    due.sort(key=lambda x: str(x.get("next_run_at") or ""))
    return due[:limit]


def list_alert_channels(user_id: Optional[str], active_only: bool = False) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            q = client.table("alert_channels").select("*").eq("user_id", uid)
            if active_only:
                q = q.eq("is_active", True)
            resp = q.order("created_at", desc=True).execute()
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_alert_channels failed: {exc}")
    rows = [c for c in _memory_store["alert_channels"].values() if c.get("user_id") == uid]
    if active_only:
        rows = [c for c in rows if c.get("is_active", True)]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows


def get_alert_channel(channel_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("alert_channels")
                .select("*")
                .eq("id", channel_id)
                .eq("user_id", uid)
                .limit(1)
                .execute()
            )
            return resp.data[0] if resp.data else None
        except Exception as exc:
            print(f"[DB] get_alert_channel failed: {exc}")
    c = _memory_store["alert_channels"].get(channel_id)
    return c if c and c.get("user_id") == uid else None


def create_alert_channel(record: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("alert_channels").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_alert_channel failed: {exc}")
    _memory_store["alert_channels"][record["id"]] = record
    return record


def update_alert_channel(
    channel_id: str, user_id: Optional[str], patch: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    patch = {**patch, "updated_at": datetime.now(timezone.utc).isoformat()}
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("alert_channels")
                .update(patch)
                .eq("id", channel_id)
                .eq("user_id", uid)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_alert_channel failed: {exc}")
    c = _memory_store["alert_channels"].get(channel_id)
    if c and c.get("user_id") == uid:
        c.update(patch)
        return c
    return None


def delete_alert_channel(channel_id: str, user_id: Optional[str]) -> bool:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("alert_channels")
                .delete()
                .eq("id", channel_id)
                .eq("user_id", uid)
                .execute()
            )
            return bool(resp.data)
        except Exception as exc:
            print(f"[DB] delete_alert_channel failed: {exc}")
    c = _memory_store["alert_channels"].get(channel_id)
    if c and c.get("user_id") == uid:
        del _memory_store["alert_channels"][channel_id]
        return True
    return False


def create_alert_delivery(record: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("alert_deliveries").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_alert_delivery failed: {exc}")
    _memory_store["alert_deliveries"].append(record)
    return record


def update_alert_delivery(delivery_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("alert_deliveries").update(patch).eq("id", delivery_id).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_alert_delivery failed: {exc}")
    for d in _memory_store["alert_deliveries"]:
        if d["id"] == delivery_id:
            d.update(patch)
            return d
    return None


def list_alert_deliveries(
    user_id: Optional[str],
    channel_id: Optional[str] = None,
    watchlist_id: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            q = client.table("alert_deliveries").select("*").eq("user_id", uid)
            if channel_id:
                q = q.eq("channel_id", channel_id)
            if watchlist_id:
                q = q.eq("watchlist_id", watchlist_id)
            resp = q.order("created_at", desc=True).limit(limit).execute()
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_alert_deliveries failed: {exc}")
    rows = [d for d in _memory_store["alert_deliveries"] if d.get("user_id") == uid]
    if channel_id:
        rows = [d for d in rows if d.get("channel_id") == channel_id]
    if watchlist_id:
        rows = [d for d in rows if d.get("watchlist_id") == watchlist_id]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows[:limit]


def list_api_keys(user_id: Optional[str]) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("api_keys")
                .select("*")
                .eq("user_id", uid)
                .order("created_at", desc=True)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_api_keys failed: {exc}")
    rows = [k for k in _memory_store["api_keys"].values() if k.get("user_id") == uid]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return rows


def count_active_api_keys(user_id: Optional[str]) -> int:
    return sum(1 for k in list_api_keys(user_id) if not k.get("revoked_at"))


def create_api_key(record: Dict[str, Any]) -> Dict[str, Any]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("api_keys").insert(record).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] create_api_key failed: {exc}")
    _memory_store["api_keys"][record["id"]] = record
    return record


def get_api_key_by_hash(key_hash: str) -> Optional[Dict[str, Any]]:
    client = get_supabase()
    if client:
        try:
            resp = client.table("api_keys").select("*").eq("key_hash", key_hash).limit(1).execute()
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] get_api_key_by_hash failed: {exc}")
    return next(
        (k for k in _memory_store["api_keys"].values() if k.get("key_hash") == key_hash),
        None,
    )


def touch_api_key_last_used(key_id: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            client.table("api_keys").update({"last_used_at": now_iso}).eq("id", key_id).execute()
            return
        except Exception:
            pass
    if key_id in _memory_store["api_keys"]:
        _memory_store["api_keys"][key_id]["last_used_at"] = now_iso


def revoke_api_key(key_id: str, user_id: Optional[str]) -> bool:
    uid = _effective_uid(user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("api_keys")
                .update({"revoked_at": now_iso})
                .eq("id", key_id)
                .eq("user_id", uid)
                .execute()
            )
            return bool(resp.data)
        except Exception as exc:
            print(f"[DB] revoke_api_key failed: {exc}")
    k = _memory_store["api_keys"].get(key_id)
    if k and k.get("user_id") == uid:
        k["revoked_at"] = now_iso
        return True
    return False


def list_user_provider_keys(user_id: Optional[str]) -> List[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = client.table("user_provider_keys").select("*").eq("user_id", uid).execute()
            return resp.data or []
        except Exception as exc:
            print(f"[DB] list_user_provider_keys failed: {exc}")
    return [
        v for (u, _), v in _memory_store["user_provider_keys"].items()
        if u == uid
    ]


def get_user_provider_key(user_id: Optional[str], provider: str) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("user_provider_keys")
                .select("*")
                .eq("user_id", uid)
                .eq("provider", provider)
                .limit(1)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] get_user_provider_key failed: {exc}")
    return _memory_store["user_provider_keys"].get((uid, provider))


def upsert_user_provider_key(record: Dict[str, Any]) -> Dict[str, Any]:
    uid = _effective_uid(record.get("user_id"))
    provider = record["provider"]
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("user_provider_keys")
                .upsert(record, on_conflict="user_id,provider")
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] upsert_user_provider_key failed: {exc}")
    _memory_store["user_provider_keys"][(uid, provider)] = record
    return record


def delete_user_provider_key(user_id: Optional[str], provider: str) -> bool:
    uid = _effective_uid(user_id)
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("user_provider_keys")
                .delete()
                .eq("user_id", uid)
                .eq("provider", provider)
                .execute()
            )
            return bool(resp.data)
        except Exception as exc:
            print(f"[DB] delete_user_provider_key failed: {exc}")
    return _memory_store["user_provider_keys"].pop((uid, provider), None) is not None


def update_user_provider_verify_status(
    user_id: Optional[str], provider: str, status: str, message: str
) -> Optional[Dict[str, Any]]:
    uid = _effective_uid(user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    patch = {
        "last_verified_at": now_iso,
        "last_verify_status": status,
        "last_verify_message": message,
        "updated_at": now_iso,
    }
    client = get_supabase()
    if client:
        try:
            resp = (
                client.table("user_provider_keys")
                .update(patch)
                .eq("user_id", uid)
                .eq("provider", provider)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception as exc:
            print(f"[DB] update_user_provider_verify_status failed: {exc}")
    rec = _memory_store["user_provider_keys"].get((uid, provider))
    if rec:
        rec.update(patch)
        return rec
    return None
