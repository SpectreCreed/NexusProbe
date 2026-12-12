"""
Mobile API — JSON REST endpoints for the Flutter Android app.
All routes are prefixed with /api/v1/.

Authentication:
  - Pass Supabase access_token as:  Authorization: Bearer <token>
  - Falls back to cookie-based auth (web sessions) when header is absent.
  - In dev/no-Supabase mode, auth is bypassed gracefully.

Endpoints:
  POST   /api/v1/auth/login
  POST   /api/v1/auth/register
  POST   /api/v1/auth/logout

  POST   /api/v1/search
  GET    /api/v1/search/{search_id}/status
  GET    /api/v1/search/{search_id}/results
  DELETE /api/v1/search/{search_id}

  GET    /api/v1/history
  GET    /api/v1/history/recent

  GET    /api/v1/export/{search_id}/json
  GET    /api/v1/export/{search_id}/pdf
"""
from __future__ import annotations

import asyncio
import csv
import json
import re
import io
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Request, HTTPException, Header, Query
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr

from app import database
from app.config import settings
from app.models import (
    AlertChannelCreateRequest,
    AlertChannelUpdateRequest,
    ApiKeyCreateRequest,
    BulkBatchResponse,
    BulkCreateRequest,
    BulkTargetInput,
    ByokUpsertRequest,
    CaseAttachSearchRequest,
    CaseCreate,
    CaseNoteCreate,
    CaseNoteUpdate,
    CaseUpdate,
    CustomReportRequest,
    GraphPivotRequest,
    OptOutRequest,
    OptOutRequestCreate,
    OptOutResponse,
    OptOutVerifyRequest,
    OsintResults,
    PivotDeepScanRequest,
    PivotDeepScanResponse,
    PublicShareAccessRequest,
    RemediationStatusPatch,
    ReportBrandingConfig,
    SearchCreate,
    SearchType,
    ShareLinkCreate,
    ShareLinkMetadata,
    WatchlistCreateRequest,
    WatchlistUpdateRequest,
)
from app.services import (
    alert_service,
    case_service,
    optout,
    provider_context,
    redaction_service,
    remediation_service,
    report_builder,
    watchlist_service,
)
from app.services.bulk_service import (
    create_bulk_batch,
    export_bulk_batch_csv,
    export_bulk_batch_json,
    get_bulk_batch,
    run_bulk_batch,
)
from app.services.case_service import build_case_dossier, merge_case_graphs
from app.services.diff_service import compute_scan_diff
from app.services.event_bus import event_bus
from app.services.geo_service import extract_search_geo, merge_case_geo
from app.services.optout import add_optout, is_opted_out, remove_optout
from app.services.osint_runner import is_deep_scan_active, run_osint, run_pivot_deep_scan
from app.services.pivot_guard import record_pivot_in_search, validate_pivot_request
from app.services.timeline_service import (
    extract_search_timeline,
    merge_case_timelines,
    summarize_timeline,
)
from app.utils.auth import (
    ALL_API_SCOPES,
    AuthContext,
    extract_user_id,
    require_scope,
    verify_search_access,
)
from app.utils.crypto import (
    build_byok_aad,
    build_channel_aad,
    decrypt_secret,
    encrypt_secret,
    generate_api_key,
    generate_webhook_secret,
    mask_secret,
)
from app.utils.rate_limit import enforce_rate_limit
from app.worker import enqueue_background_job, enqueue_watchlist_run

router = APIRouter(prefix="/api/v1", tags=["mobile-api"])

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_user(request: Request, authorization: Optional[str] = None) -> Optional[str]:
    """
    Try to identify the current user.
    Priority: Authorization header → cookie.
    Returns Supabase user ID string or None (guest mode).
    """
    return extract_user_id(request, authorization)


def _error(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"success": False, "error": message}, status_code=status_code)


def _ok(data: dict = None, message: str = "ok") -> JSONResponse:
    payload = {"success": True, "message": message}
    if data is not None:
        payload.update(data)
    return JSONResponse(payload)


# ---------------------------------------------------------------------------
# Auth endpoints
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/auth/login", summary="Login with email + password")
async def api_login(body: LoginRequest):
    """Returns a Supabase access_token on success."""
    if not settings.has_supabase:
        # Dev mode: accept any credentials, return a mock token
        return _ok(
            {
                "access_token": "dev-mock-token",
                "user": {"email": body.email},
            },
            message="Logged in (dev mode)",
        )
    try:
        client = database.get_supabase()
        auth_resp = client.auth.sign_in_with_password(
            {"email": body.email, "password": body.password}
        )
        return _ok(
            {
                "access_token": auth_resp.session.access_token,
                "refresh_token": auth_resp.session.refresh_token,
                "user": {
                    "email": auth_resp.user.email,
                    "id": str(auth_resp.user.id),
                },
            },
            message="Login successful",
        )
    except Exception as exc:
        return _error("Invalid email or password.", status_code=401)


@router.post("/auth/register", summary="Register a new account")
async def api_register(body: RegisterRequest):
    if not settings.has_supabase:
        return _ok(message="Registered (dev mode). Proceed to login.")
    try:
        client = database.get_supabase()
        client.auth.sign_up({"email": body.email, "password": body.password})
        return _ok(message="Registration successful. Check your email to confirm.")
    except Exception as exc:
        return _error(str(exc), status_code=400)


@router.post("/auth/logout", summary="Invalidate the current session")
async def api_logout(authorization: Optional[str] = Header(None)):
    resp = _ok(message="Logged out.")
    resp.delete_cookie("access_token")
    resp.delete_cookie("user_email")
    return resp


# ---------------------------------------------------------------------------
# Search endpoints
# ---------------------------------------------------------------------------

class SearchRequest(BaseModel):
    email: Optional[str] = None
    query: Optional[str] = None
    target_type: Optional[SearchType] = None
    force_refresh: bool = False


@router.post("/search", summary="Kick off an OSINT search", dependencies=[Depends(enforce_rate_limit)])
async def api_start_search(
    body: SearchRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Validates the target (email, username, full name, domain, or phone),
    creates a search record, and queues the 3-wave OSINT job.
    """
    try:
        validated = SearchCreate(
            email=body.email,
            query=body.query,
            target_type=body.target_type,
            force_refresh=body.force_refresh,
        )
    except Exception as exc:
        return _error(str(exc))

    target = validated.query or ""
    target_type = validated.target_type or SearchType.EMAIL
    if await is_opted_out(target):
        raise HTTPException(status_code=451, detail="Target has opted out of searches.")
    display_label = f"@{target}" if target_type == SearchType.USERNAME else target

    user_id = _extract_user(request, authorization)
    record = database.create_search(user_id=user_id, email=display_label)
    search_id = record["id"]

    # Queue background OSINT job (2-arg call for EMAIL preserves test/caller compatibility)
    if body.force_refresh:
        background_tasks.add_task(run_osint, search_id, target, target_type, True)
    elif target_type == SearchType.EMAIL:
        background_tasks.add_task(run_osint, search_id, target)
    else:
        background_tasks.add_task(run_osint, search_id, target, target_type)

    return _ok(
        {
            "search_id": search_id,
            "target": target,
            "target_type": target_type.value,
            "email": display_label,
            "status": "processing",
        },
        message="Search started.",
    )


@router.get("/search/{search_id}/status", summary="Poll OSINT job status")
async def api_search_status(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Lightweight polling endpoint.
    Returns: status (pending|processing|completed|failed), progress_pct estimate.
    """
    user_id = _extract_user(request, authorization)
    record = verify_search_access(database.get_search(search_id), user_id)

    status = record.get("status", "pending")

    # Rough progress estimate for UI spinner
    progress_map = {
        "pending": 5,
        "processing": 50,
        "completed": 100,
        "failed": 0,
    }

    return JSONResponse(
        {
            "search_id": search_id,
            "email": record.get("email", ""),
            "status": status,
            "progress_pct": progress_map.get(status, 0),
            "error_message": record.get("error_message") if status == "failed" else None,
        }
    )


@router.get("/search/{search_id}/results", summary="Get full OSINT results")
async def api_search_results(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Returns the complete OSINT payload once the job is completed.
    Clients should poll /status first and only call this when status == 'completed'.
    """
    user_id = _extract_user(request, authorization)
    record = verify_search_access(database.get_search(search_id), user_id)

    status = record.get("status", "pending")

    if status in ("pending", "processing"):
        return JSONResponse(
            {"search_id": search_id, "status": status, "results": None},
            status_code=202,
        )

    if status == "failed":
        return JSONResponse(
            {
                "search_id": search_id,
                "status": "failed",
                "error": record.get("error_message", "Unknown error"),
                "results": None,
            },
            status_code=200,
        )

    return JSONResponse(
        {
            "search_id": search_id,
            "email": record.get("email", ""),
            "status": "completed",
            "results": record.get("results") or {},
        }
    )


@router.get("/search/{search_id}/stream", summary="Stream live OSINT progress via SSE")
async def api_search_stream(
    search_id: str,
    request: Request,
    since: int = Query(0, ge=0),
    authorization: Optional[str] = Header(None),
):
    """
    Server-Sent Events stream for live Wave 1/2/3 & Deep Scan updates.
    Replays buffered events from `since` and falls back to DB snapshot if evicted.
    """
    user_id = _extract_user(request, authorization)
    record = verify_search_access(database.get_search(search_id), user_id)

    async def event_generator():
        # DB fallback for completed/failed searches not currently in event_bus
        if not event_bus.has_channel(search_id) and record.get("status") in ("completed", "failed"):
            status_val = record.get("status")
            if status_val == "completed":
                results_payload = record.get("results") or {}
                yield f"id: 1\nevent: partial_results\ndata: {json.dumps(results_payload)}\n\n"
                yield f"id: 2\nevent: stage\ndata: {json.dumps({'stage': 'completed', 'progress': 100})}\n\n"
            else:
                err_payload = {"stage": "failed", "error": record.get("error_message") or "Search failed."}
                yield f"id: 1\nevent: stage\ndata: {json.dumps(err_payload)}\n\n"
            return

        sub_iter = event_bus.subscribe(search_id, since_seq=since)
        next_task: Optional[asyncio.Task] = None
        try:
            while True:
                if await request.is_disconnected():
                    break
                if next_task is None:
                    next_task = asyncio.create_task(sub_iter.__anext__())
                done, _ = await asyncio.wait(
                    {next_task},
                    timeout=float(settings.sse_heartbeat_seconds),
                )
                if not done:
                    yield ": heartbeat\n\n"
                    continue
                try:
                    msg = next_task.result()
                except StopAsyncIteration:
                    break
                finally:
                    next_task = None
                yield f"id: {msg.seq}\nevent: {msg.event}\ndata: {json.dumps(msg.data)}\n\n"
        finally:
            if next_task is not None and not next_task.done():
                next_task.cancel()
            await sub_iter.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/search/{search_id}/pivot",
    status_code=202,
    summary="Run human-in-the-loop Deep Scan on a discovered username pivot",
    dependencies=[Depends(enforce_rate_limit)],
)
async def api_pivot_deep_scan(
    search_id: str,
    body: PivotDeepScanRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Triggers Maigret + curated social checks on a specific handle and merges
    findings into the existing search record while streaming via SSE.
    """
    user_id = _extract_user(request, authorization)
    verify_search_access(database.get_search(search_id), user_id)

    cleaned_handle = body.handle.strip().lstrip("@")
    if not cleaned_handle or len(cleaned_handle) > 64 or " " in cleaned_handle:
        return _error("Invalid handle for deep scan.", status_code=400)

    if await is_opted_out(cleaned_handle):
        raise HTTPException(status_code=451, detail="Target has opted out of searches.")

    if is_deep_scan_active(search_id, cleaned_handle):
        return _error(f"Deep scan already in progress for '{cleaned_handle}'.", status_code=409)

    stream_from_seq = event_bus.reopen(search_id)
    asyncio.create_task(
        run_pivot_deep_scan(
            search_id,
            cleaned_handle,
            include_maigret=body.include_maigret,
            top_sites=body.top_sites,
        )
    )
    resp_model = PivotDeepScanResponse(
        search_id=search_id,
        handle=cleaned_handle,
        status="scanning",
        stream_from_seq=stream_from_seq,
    )
    return JSONResponse(resp_model.model_dump(), status_code=202)


@router.post("/optout", status_code=201, response_model=OptOutResponse, summary="Opt out a target from OSINT searches")
async def api_add_optout(body: OptOutRequest):
    target_hash = await add_optout(body.target, reason=body.reason)
    return OptOutResponse(status="opted_out", target_hash=target_hash)


@router.delete("/optout", status_code=200, response_model=OptOutResponse, summary="Remove a target opt-out")
async def api_remove_optout(body: OptOutRequest):
    target_hash = await remove_optout(body.target)
    return OptOutResponse(status="removed", target_hash=target_hash)


@router.delete("/search/{search_id}", summary="Delete a search record")
async def api_delete_search(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """Removes a search record. Only the owning user may delete their records."""
    user_id = _extract_user(request, authorization)
    verify_search_access(database.get_search(search_id), user_id)

    if settings.has_supabase:
        try:
            client = database.get_supabase()
            client.table("searches").delete().eq("id", search_id).execute()
        except Exception as exc:
            return _error(f"Could not delete: {exc}", status_code=500)
    else:
        # In-memory fallback
        from app.database import _memory_store
        _memory_store["searches"] = [
            s for s in _memory_store["searches"] if s["id"] != search_id
        ]

    return _ok(message="Search deleted.")


@router.get("/search/{search_id}/diff/{other_id}", summary="Compare two scans of the same target")
async def api_search_diff(
    search_id: str,
    other_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Compare `search_id` against `other_id` (or `other_id='previous'` to auto-select
    the most recent prior completed scan of the same target).
    """
    user_id = _extract_user(request, authorization)
    newer_rec = verify_search_access(database.get_search(search_id), user_id)

    if other_id == "previous":
        pool = (
            database.get_user_searches(user_id, limit=100)
            if user_id
            else database.get_all_searches(limit=100)
        )
        target_key = (newer_rec.get("email") or "").strip().lower()
        newer_created = str(newer_rec.get("created_at") or "")
        candidates = [
            s
            for s in pool
            if s.get("id") != search_id
            and s.get("status") == "completed"
            and (s.get("email") or "").strip().lower() == target_key
            and str(s.get("created_at") or "") <= newer_created
        ]
        if not candidates:
            raise HTTPException(status_code=404, detail="No previous completed scan found for this target.")
        older_rec = candidates[0]
    else:
        older_rec = verify_search_access(database.get_search(other_id), user_id)

    older_res = OsintResults(**(older_rec.get("results") or {}))
    newer_res = OsintResults(**(newer_rec.get("results") or {}))
    diff = compute_scan_diff(older_res, newer_res, older_rec["id"], newer_rec["id"])
    return JSONResponse(diff.model_dump(mode="json"))


@router.get("/diff", summary="Compare two scans by query parameters")
async def api_diff_query(
    base_id: str,
    compare_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """Compare `base_id` (older) against `compare_id` (newer) using diff_service."""
    user_id = _extract_user(request, authorization)
    older_rec = verify_search_access(database.get_search(base_id), user_id)
    newer_rec = verify_search_access(database.get_search(compare_id), user_id)
    older_res = OsintResults(**(older_rec.get("results") or {}))
    newer_res = OsintResults(**(newer_rec.get("results") or {}))
    diff = compute_scan_diff(older_res, newer_res, older_rec["id"], newer_rec["id"])
    return JSONResponse(diff.model_dump(mode="json"))


@router.get("/search/quick-index", summary="Lightweight recent searches index for Command Palette")
async def api_search_quick_index(
    request: Request,
    limit: int = Query(25, ge=1, le=100),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rows = (
        database.get_user_searches(user_id, limit=limit)
        if user_id
        else database.get_all_searches(limit=limit)
    )
    items = [
        {
            "id": r.get("id"),
            "target": r.get("email") or r.get("target") or "",
            "status": r.get("status"),
            "created_at": r.get("created_at"),
        }
        for r in rows
    ]
    return _ok({"items": items})


@router.get("/jobs", summary="List background jobs")
async def api_list_jobs(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    jobs = await database.list_background_jobs(user_id=user_id, limit=limit)
    return _ok({"jobs": jobs})


@router.get("/jobs/{job_id}", summary="Get a single background job")
async def api_get_job(
    job_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    job = await database.get_background_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.get("user_id") and user_id and job.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return _ok({"job": job})


@router.post("/jobs/{job_id}/cancel", summary="Cancel a queued/running background job")
async def api_cancel_job(
    job_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    job = await database.get_background_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.get("user_id") and user_id and job.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if job.get("status") in ("completed", "failed", "cancelled"):
        return _ok({"job": job}, message="Job already in terminal state.")
    updated = await database.update_background_job(job_id, status="cancelled")
    return _ok({"job": updated}, message="Job cancelled.")


# ---------------------------------------------------------------------------
# Bulk JSON API endpoints (Phase 5)
# ---------------------------------------------------------------------------

@router.post("/bulk", status_code=202, summary="Start a bulk multi-target OSINT batch", dependencies=[Depends(enforce_rate_limit)])
async def api_bulk_create(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """Accepts JSON BulkCreateRequest or multipart CSV upload."""
    user_id = _extract_user(request, authorization)
    ctype = (request.headers.get("content-type") or "").lower()
    targets: list[BulkTargetInput] = []
    force_refresh = False

    if "multipart/form-data" in ctype:
        form = await request.form()
        force_refresh = str(form.get("force_refresh") or "false").lower() in ("1", "true", "yes")
        default_type = str(form.get("target_type") or "auto")
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            raw_bytes = await upload.read()
            text = raw_bytes.decode("utf-8", errors="replace")
            reader = csv.reader(io.StringIO(text))
            for idx, row in enumerate(reader):
                if not row:
                    continue
                first = row[0].strip()
                if idx == 0 and first.lower() in ("target", "email", "query"):
                    continue
                t_type = row[1].strip() if len(row) > 1 and row[1].strip() else default_type
                targets.append(BulkTargetInput(target=first, target_type=t_type))
    else:
        raw_body = await request.json()
        parsed = BulkCreateRequest(**raw_body)
        targets = parsed.targets
        force_refresh = parsed.force_refresh

    if not targets:
        return _error("No targets provided for bulk scan.", status_code=400)

    batch = create_bulk_batch(targets, user_id=user_id, force_refresh=force_refresh)
    await enqueue_background_job(
        "bulk_scan",
        user_id=user_id,
        payload={"batch_id": batch.batch_id},
        progress_total=len(targets),
    )
    return JSONResponse(batch.model_dump(mode="json"), status_code=202)


@router.get("/bulk/{batch_id}", response_model=BulkBatchResponse, summary="Get bulk batch status")
async def api_bulk_status(batch_id: str):
    batch = get_bulk_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Bulk batch not found.")
    return batch


@router.get("/bulk/{batch_id}/export", summary="Export bulk batch results as JSON or CSV")
async def api_bulk_export(batch_id: str, format: str = Query("json", pattern="^(json|csv)$")):
    if format == "csv":
        content = export_bulk_batch_csv(batch_id)
        if content is None:
            raise HTTPException(status_code=404, detail="Bulk batch not found.")
        return StreamingResponse(
            io.BytesIO(content.encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=nexusprobe_bulk_{batch_id[:8]}.csv"},
        )
    content = export_bulk_batch_json(batch_id)
    if content is None:
        raise HTTPException(status_code=404, detail="Bulk batch not found.")
    return StreamingResponse(
        io.BytesIO(content.encode("utf-8")),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=nexusprobe_bulk_{batch_id[:8]}.json"},
    )


# ---------------------------------------------------------------------------
# History endpoints
# ---------------------------------------------------------------------------

@router.get("/history", summary="Get paginated search history")
async def api_history(
    request: Request,
    authorization: Optional[str] = Header(None),
    target_type: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """Returns the authenticated user's search history (most recent first)."""
    user_id = _extract_user(request, authorization)

    fetch_limit = max(limit + offset, 100)
    if user_id:
        searches = database.get_user_searches(user_id, limit=fetch_limit)
    else:
        searches = database.get_all_searches(limit=fetch_limit)

    filtered = []
    for s in searches:
        res = s.get("results") or {}
        s_type = str(res.get("target_type") or "email").lower()
        target_val = str(res.get("target") or s.get("email") or "")
        if target_type and target_type.lower() != "all" and s_type != target_type.lower():
            continue
        if q and q.strip().lower() not in target_val.lower():
            continue
        filtered.append({
            "id": s.get("id"),
            "email": s.get("email"),
            "target": target_val,
            "target_type": s_type,
            "status": s.get("status"),
            "risk_score": (res.get("risk") or {}).get("score"),
            "created_at": s.get("created_at"),
        })

    sliced = filtered[offset : offset + limit]
    return JSONResponse({"searches": sliced, "total": len(filtered)})


@router.get("/history/recent", summary="Get last 5 searches for home screen")
async def api_recent(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """Returns up to 5 most recent searches for the home screen carousel."""
    user_id = _extract_user(request, authorization)

    if user_id:
        searches = database.get_user_searches(user_id, limit=5)
    else:
        searches = database.get_all_searches(limit=5)

    slim = [
        {
            "id": s.get("id"),
            "email": s.get("email"),
            "status": s.get("status"),
            "created_at": s.get("created_at"),
        }
        for s in searches
    ]
    return JSONResponse({"searches": slim})


# ---------------------------------------------------------------------------
# Export endpoints
# ---------------------------------------------------------------------------

@router.get("/export/{search_id}/json", summary="Download results as JSON")
async def api_export_json(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    record = verify_search_access(database.get_search(search_id), user_id)
    if record.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Results not available")

    content = json.dumps(record.get("results", {}), indent=2, default=str)
    raw_name = f"osint_{record['email'].replace('@', '_at_')}_{search_id[:8]}.json"
    filename = raw_name.encode("ascii", errors="ignore").decode("ascii") or f"osint_{search_id[:8]}.json"

    return StreamingResponse(
        io.BytesIO(content.encode()),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/export/{search_id}/pdf", summary="Download results as PDF")
async def api_export_pdf(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    record = verify_search_access(database.get_search(search_id), user_id)
    if record.get("status") != "completed":
        raise HTTPException(status_code=404, detail="Results not available")

    try:
        # Re-use the PDF generator from reports route
        from app.routes.reports import _generate_pdf
        pdf_bytes = _generate_pdf(record)
        raw_name = f"osint_{record['email'].replace('@', '_at_')}_{search_id[:8]}.pdf"
        filename = raw_name.encode("ascii", errors="ignore").decode("ascii") or f"osint_{search_id[:8]}.pdf"
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {exc}")


# ---------------------------------------------------------------------------
# Bulk endpoints (Phase 2)
# ---------------------------------------------------------------------------

class BulkRequest(BaseModel):
    emails: list[str]


@router.post("/bulk", summary="Start a bulk OSINT scan")
async def api_bulk_scan(
    body: BulkRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Accepts a list of emails (max 25), creates a batch, and queues OSINT jobs.
    Returns the batch_id for polling.
    """
    from app import database as db
    import re as _re
    _EMAIL_RE = _re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")

    emails = [e.strip().lower() for e in body.emails if _EMAIL_RE.match(e.strip().lower())]
    emails = list(dict.fromkeys(emails))[:25]  # deduplicate and cap

    if not emails:
        return _error("No valid email addresses provided.")

    user_id = _extract_user(request, authorization)

    search_ids = []
    for email in emails:
        record = db.create_search(user_id=user_id, email=email)
        search_ids.append(record["id"])
        background_tasks.add_task(run_osint, record["id"], email)

    batch = db.create_batch(search_ids=search_ids, emails=emails)
    return _ok({"batch_id": batch["id"], "email_count": len(emails), "emails": emails}, message="Bulk scan started.")


@router.get("/bulk/{batch_id}/status", summary="Poll bulk batch status")
async def api_bulk_status(batch_id: str):
    """Returns live status for all searches in the batch."""
    from app import database as db
    batch = db.get_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")

    statuses = []
    completed = failed = 0
    for sid in batch.get("search_ids", []):
        rec = db.get_search(sid)
        if not rec:
            continue
        s = rec.get("status", "pending")
        if s == "completed": completed += 1
        elif s == "failed": failed += 1
        risk = None
        if s == "completed" and rec.get("results"):
            r = rec["results"].get("risk", {})
            risk = {"score": r.get("score", 0), "label": r.get("label", "Unknown")}
        statuses.append({"search_id": sid, "email": rec.get("email"), "status": s, "risk": risk})

    total = len(statuses)
    all_done = (completed + failed) == total
    return JSONResponse({
        "batch_id": batch_id,
        "status": "completed" if all_done else "processing",
        "total": total, "completed": completed, "failed": failed,
        "progress_pct": int((completed + failed) / total * 100) if total else 0,
        "searches": statuses,
    })


# ---------------------------------------------------------------------------
# Phase B: Cases, Case Notes, Graph Pivot, Timeline & Geo Endpoints
# ---------------------------------------------------------------------------

@router.post("/cases", status_code=201, summary="Create an analyst case workspace")
async def api_create_case(
    body: CaseCreate,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    case = database.create_case(user_id, body.model_dump())
    return JSONResponse({"success": True, "message": "Case created.", "case": case}, status_code=201)


@router.get("/cases", summary="List analyst cases")
async def api_list_cases(
    request: Request,
    status: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    cases = database.list_cases(user_id, status=status, q=q)
    return _ok({"cases": cases, "total": len(cases)})


@router.get("/cases/{case_id}", summary="Get case details, linked searches, and notes")
async def api_get_case(
    case_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    case = database.get_case(case_id, user_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found.")
    searches = database.get_case_searches(case_id, user_id)
    notes = database.list_case_notes(case_id, user_id)
    return _ok({"case": case, "searches": searches, "notes": notes})


@router.patch("/cases/{case_id}", summary="Update case metadata")
async def api_update_case(
    case_id: str,
    body: CaseUpdate,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    updated = database.update_case(case_id, user_id, body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Case not found.")
    return _ok({"case": updated})


@router.delete("/cases/{case_id}", summary="Delete a case workspace")
async def api_delete_case(
    case_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.delete_case(case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    return _ok({"deleted": True, "case_id": case_id})


@router.post("/cases/{case_id}/searches", summary="Attach a search to a case")
async def api_attach_search_to_case(
    case_id: str,
    body: CaseAttachSearchRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    verify_search_access(database.get_search(body.search_id), user_id)
    link = database.attach_search_to_case(case_id, body.search_id, user_id, notes=body.notes)
    if not link:
        raise HTTPException(status_code=404, detail="Case not found.")
    return _ok({"attached": True, "case_id": case_id, "search_id": body.search_id})


@router.delete("/cases/{case_id}/searches/{search_id}", summary="Detach a search from a case")
async def api_detach_search_from_case(
    case_id: str,
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.detach_search_from_case(case_id, search_id, user_id):
        raise HTTPException(status_code=404, detail="Case or link not found.")
    return _ok({"detached": True, "case_id": case_id, "search_id": search_id})


@router.get("/cases/{case_id}/notes", summary="List case analyst notes")
async def api_list_case_notes(
    case_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.get_case(case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    notes = database.list_case_notes(case_id, user_id)
    return _ok({"notes": notes})


@router.post("/cases/{case_id}/notes", status_code=201, summary="Create a case note")
async def api_create_case_note(
    case_id: str,
    body: CaseNoteCreate,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    note = database.create_case_note(case_id, user_id, body.model_dump())
    if not note:
        raise HTTPException(status_code=404, detail="Case not found.")
    return JSONResponse({"success": True, "message": "Note created.", "note": note}, status_code=201)


@router.patch("/cases/{case_id}/notes/{note_id}", summary="Update a case note")
async def api_update_case_note(
    case_id: str,
    note_id: str,
    body: CaseNoteUpdate,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    note = database.update_case_note(case_id, note_id, user_id, body.model_dump(exclude_none=True))
    if not note:
        raise HTTPException(status_code=404, detail="Case or note not found.")
    return _ok({"note": note})


@router.delete("/cases/{case_id}/notes/{note_id}", summary="Delete a case note")
async def api_delete_case_note(
    case_id: str,
    note_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.delete_case_note(case_id, note_id, user_id):
        raise HTTPException(status_code=404, detail="Case or note not found.")
    return _ok({"deleted": True, "note_id": note_id})


@router.get("/cases/{case_id}/graph", summary="Get merged identity graph across all searches in a case")
async def api_case_graph(
    case_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.get_case(case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    searches = database.get_case_searches(case_id, user_id)
    graph = merge_case_graphs(searches)
    return _ok({"graph": graph})


@router.get("/cases/{case_id}/timeline", summary="Get merged chronological timeline for a case")
async def api_case_timeline(
    case_id: str,
    request: Request,
    category: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.get_case(case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    searches = database.get_case_searches(case_id, user_id)
    tl = merge_case_timelines(searches)
    events = tl["events"]
    if category and category != "all":
        events = [e for e in events if e["category"] == category]
    if severity and severity != "all":
        events = [e for e in events if e["severity"] == severity]
    return _ok({"events": events, "stats": summarize_timeline(events)})


@router.get("/cases/{case_id}/geo", summary="Get merged geo & infrastructure points for a case")
async def api_case_geo(
    case_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if not database.get_case(case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")
    searches = database.get_case_searches(case_id, user_id)
    geo = await merge_case_geo(searches)
    return _ok(geo)


@router.get("/cases/{case_id}/export", summary="Export combined Case Dossier JSON")
async def api_case_export(
    case_id: str,
    request: Request,
    format: str = Query("download"),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    dossier = await build_case_dossier(case_id, user_id)
    if not dossier:
        raise HTTPException(status_code=404, detail="Case not found.")
    if format == "envelope":
        return _ok({"dossier": dossier})
    return JSONResponse(
        content=dossier,
        headers={
            "Content-Disposition": f'attachment; filename="nexusprobe-case-{case_id[:8]}.json"'
        },
    )


@router.post("/search/{search_id}/graph-pivot", status_code=202, summary="Trigger live graph node pivot & scan")
async def api_graph_pivot(
    search_id: str,
    body: GraphPivotRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rec = verify_search_access(database.get_search(search_id), user_id)
    canon_key = validate_pivot_request(
        rec,
        node_id=body.node_id,
        node_type=body.node_type,
        value=body.value,
        depth=body.depth,
    )
    job = await enqueue_background_job(
        "graph_pivot",
        user_id=user_id,
        payload={
            "search_id": search_id,
            "node_id": body.node_id,
            "node_type": body.node_type,
            "value": body.value,
            "depth": body.depth,
        },
        progress_total=1,
    )
    record_pivot_in_search(
        search_id,
        canon_key=canon_key,
        node_id=body.node_id,
        depth=body.depth,
        job_id=job["id"],
    )
    return JSONResponse(
        {
            "success": True,
            "message": "Graph pivot queued.",
            "job_id": job["id"],
            "search_id": search_id,
            "node_id": body.node_id,
            "pivot_type": body.node_type,
            "pivot_value": body.value,
            "depth": body.depth,
            "status": "queued",
        },
        status_code=202,
    )


@router.get("/search/{search_id}/timeline", summary="Get chronological timeline for a search")
async def api_search_timeline(
    search_id: str,
    request: Request,
    category: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rec = verify_search_access(database.get_search(search_id), user_id)
    events = extract_search_timeline(rec)
    if category and category != "all":
        events = [e for e in events if e["category"] == category]
    if severity and severity != "all":
        events = [e for e in events if e["severity"] == severity]
    return _ok({"events": events, "stats": summarize_timeline(events)})


@router.get("/search/{search_id}/geo", summary="Get geo & infrastructure points for a search")
async def api_search_geo(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rec = verify_search_access(database.get_search(search_id), user_id)
    geo = await extract_search_geo(rec)
    return _ok(geo)


@router.get("/search/{search_id}/cases", summary="List cases linked to a search")
async def api_search_cases(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    verify_search_access(database.get_search(search_id), user_id)
    cases = database.get_cases_for_search(search_id, user_id)
    return _ok({"cases": cases})


# ---------------------------------------------------------------------------
# Phase C: Public Opt-Out Portal, Self-Audit, Shareable Links & Report Builder
# ---------------------------------------------------------------------------

@router.post("/optout/request", summary="Request an opt-out verification challenge (public)")
async def api_optout_request(
    body: OptOutRequestCreate,
    request: Request,
):
    client_ip = request.client.host if request.client else None
    ok_turnstile = await optout.verify_turnstile_token(body.turnstile_token, client_ip)
    if not ok_turnstile:
        raise HTTPException(status_code=400, detail="CAPTCHA verification failed.")
    try:
        res = await optout.create_verification_challenge(
            target=body.target,
            target_type=body.target_type,
            verification_method=body.verification_method,
            requester_ip=client_ip,
        )
        return _ok(res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/optout/verify", summary="Verify an opt-out challenge (public)")
async def api_optout_verify(body: OptOutVerifyRequest):
    try:
        rec = await optout.verify_challenge(
            request_id=body.request_id,
            code=body.code,
            profile_url=body.profile_url,
        )
        return _ok({
            "request_id": rec["id"],
            "status": rec["status"],
            "verified_at": rec.get("verified_at"),
        })
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/optout/status", summary="Check opt-out verification status (public, non-oracle)")
async def api_optout_status(request_id: str = Query(...)):
    rec = database.get_optout_request(request_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Verification request not found.")
    return _ok({
        "request_id": rec["id"],
        "status": rec["status"],
        "verified_at": rec.get("verified_at"),
        "expires_at": rec.get("expires_at"),
    })


@router.post("/self-audit/{search_id}/generate", summary="Generate or refresh Self-Audit remediation plan")
async def api_self_audit_generate(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rec = verify_search_access(database.get_search(search_id), user_id)
    summary = remediation_service.generate_self_audit(user_id, rec)
    return _ok({"summary": summary.model_dump(mode="json")})


@router.get("/self-audit/{search_id}", summary="Get Self-Audit remediation summary")
async def api_self_audit_get(
    search_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rec = verify_search_access(database.get_search(search_id), user_id)
    summary = remediation_service.get_self_audit(user_id, rec)
    return _ok({"summary": summary.model_dump(mode="json")})


@router.patch("/self-audit/items/{item_id}", summary="Update remediation item status")
async def api_self_audit_patch_item(
    item_id: str,
    body: RemediationStatusPatch,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    updated = database.update_remediation_item_status(user_id, item_id, body.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Remediation item not found.")
    rec = verify_search_access(database.get_search(updated["search_id"]), user_id)
    summary = remediation_service.get_self_audit(user_id, rec)
    return _ok({"item": updated, "summary": summary.model_dump(mode="json")})


def _to_share_meta(row: dict) -> dict:
    from datetime import datetime, timezone
    now_iso = datetime.now(timezone.utc).isoformat()
    revoked = bool(row.get("revoked_at"))
    expired = str(row.get("expires_at") or "") <= now_iso
    max_v = row.get("max_views")
    over_views = max_v is not None and int(row.get("view_count", 0)) >= int(max_v)
    return ShareLinkMetadata(
        id=row["id"],
        resource_type=row["resource_type"],
        resource_id=row["resource_id"],
        title=row.get("title"),
        redaction_mode=row.get("redaction_mode", "partial"),
        has_passphrase=bool(row.get("passphrase_hash")),
        max_views=max_v,
        view_count=int(row.get("view_count", 0)),
        expires_at=row["expires_at"],
        revoked_at=row.get("revoked_at"),
        last_accessed_at=row.get("last_accessed_at"),
        created_at=row["created_at"],
        is_active=not (revoked or expired or over_views),
    ).model_dump(mode="json")


@router.post("/shares", status_code=201, summary="Create a time-limited, redacted shareable link")
async def api_create_share(
    body: ShareLinkCreate,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    from datetime import datetime, timedelta, timezone
    import uuid as _uuid

    user_id = _extract_user(request, authorization)
    if body.resource_type == "search":
        verify_search_access(database.get_search(body.resource_id), user_id)
    else:
        if not database.get_case(body.resource_id, user_id):
            raise HTTPException(status_code=404, detail="Case not found.")

    raw_token, token_hash = redaction_service.generate_share_token()
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(hours=body.expires_in_hours)).isoformat()
    pass_hash = redaction_service.hash_passphrase(body.passphrase) if body.passphrase else None

    row = database.create_shared_report({
        "id": str(_uuid.uuid4()),
        "user_id": database._effective_uid(user_id),
        "resource_type": body.resource_type,
        "resource_id": body.resource_id,
        "token_hash": token_hash,
        "title": body.title,
        "redaction_mode": body.redaction_mode,
        "passphrase_hash": pass_hash,
        "max_views": body.max_views,
        "view_count": 0,
        "expires_at": expires_at,
        "revoked_at": None,
        "last_accessed_at": None,
        "created_at": now.isoformat(),
    })
    share_url = f"{settings.public_app_url.rstrip('/')}/share/{raw_token}"
    return JSONResponse(
        {
            "success": True,
            "message": "Share link created.",
            "share": _to_share_meta(row),
            "token": raw_token,
            "share_url": share_url,
        },
        status_code=201,
    )


@router.get("/shares", summary="List user's shareable links")
async def api_list_shares(
    request: Request,
    resource_type: Optional[str] = Query(None),
    resource_id: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    rows = database.list_shared_reports(user_id, resource_type=resource_type, resource_id=resource_id)
    return _ok({"shares": [_to_share_meta(r) for r in rows]})


@router.delete("/shares/{share_id}", summary="Revoke a shareable link")
async def api_revoke_share(
    share_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    revoked = database.revoke_shared_report(user_id, share_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="Share link not found.")
    return _ok({"share": _to_share_meta(revoked)})


@router.post("/public/shares/{token}", summary="Access a public redacted shareable report")
async def api_public_access_share(token: str, body: PublicShareAccessRequest):
    from datetime import datetime, timezone

    token_hash = redaction_service.hash_share_token(token)
    row = database.get_shared_report_by_token_hash(token_hash)
    if not row:
        raise HTTPException(status_code=404, detail="Shared report not found.")

    now_iso = datetime.now(timezone.utc).isoformat()
    if row.get("revoked_at") or str(row.get("expires_at") or "") <= now_iso:
        raise HTTPException(status_code=410, detail="This shared report has expired or been revoked.")

    max_v = row.get("max_views")
    if max_v is not None and int(row.get("view_count", 0)) >= int(max_v):
        raise HTTPException(status_code=410, detail="This shared report has reached its maximum view limit.")

    if row.get("passphrase_hash"):
        if not body.passphrase or not redaction_service.verify_passphrase(body.passphrase, row["passphrase_hash"]):
            return JSONResponse(
                {"detail": "Passphrase required.", "requires_passphrase": True},
                status_code=401,
            )

    mode = row.get("redaction_mode", "partial")
    if row["resource_type"] == "search":
        rec = database.get_search(row["resource_id"])
        if not rec:
            raise HTTPException(status_code=404, detail="Underlying search not found.")
        payload = redaction_service.redact_search_payload(rec, mode)
    else:
        dossier = await case_service.build_case_dossier(row["resource_id"], None)
        if not dossier:
            # fallback lookup ignoring user_id
            raw_case = next((c for c in database._memory_store.get("cases", []) if c["id"] == row["resource_id"]), None)
            if not raw_case:
                raise HTTPException(status_code=404, detail="Underlying case not found.")
            dossier = {"case": raw_case, "searches": [], "notes": []}
        payload = redaction_service.redact_case_payload(dossier, mode)

    updated = database.increment_shared_report_views(row["id"]) or row
    return JSONResponse(
        {
            "success": True,
            "share": _to_share_meta(updated),
            "resource_type": row["resource_type"],
            "payload": payload,
        },
        headers={
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )


@router.get("/settings/branding", summary="Get organization report branding settings")
async def api_get_branding(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    branding = database.get_report_branding(user_id)
    return _ok({"branding": branding})


@router.put("/settings/branding", summary="Update organization report branding settings")
async def api_put_branding(
    body: ReportBrandingConfig,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    saved = database.upsert_report_branding(user_id, body.model_dump())
    return _ok({"branding": saved})


@router.post("/export/custom", summary="Generate custom branded HTML5 or PDF report")
async def api_export_custom_report(
    body: CustomReportRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _extract_user(request, authorization)
    if body.search_id:
        verify_search_access(database.get_search(body.search_id), user_id)
    elif body.case_id and not database.get_case(body.case_id, user_id):
        raise HTTPException(status_code=404, detail="Case not found.")

    try:
        content, media_type, filename = await report_builder.generate_custom_report(user_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Phase D: Watchlists, Alert Channels, Developer API Keys & BYOK
# ---------------------------------------------------------------------------

def _safe_channel_response(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "channel_type": row["channel_type"],
        "config_hint": row.get("config_hint", ""),
        "has_signing_secret": bool(row.get("encrypted_signing_secret")),
        "is_active": bool(row.get("is_active", True)),
        "last_tested_at": row.get("last_tested_at"),
        "last_test_status": row.get("last_test_status"),
        "created_at": row.get("created_at"),
    }


def _safe_api_key_response(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "key_prefix": row["key_prefix"],
        "scopes": row.get("scopes") or [],
        "last_used_at": row.get("last_used_at"),
        "expires_at": row.get("expires_at"),
        "revoked_at": row.get("revoked_at"),
        "created_at": row.get("created_at"),
    }


@router.get("/watchlists", summary="List monitored watchlist targets")
async def api_list_watchlists(ctx: AuthContext = Depends(require_scope("watchlists:read"))):
    items = database.list_watchlists(ctx.user_id)
    return _ok({
        "watchlists": items,
        "count": len(items),
        "limit": settings.watchlist_max_per_user,
    })


@router.post("/watchlists", status_code=201, summary="Add a target to watchlist")
async def api_create_watchlist(
    body: WatchlistCreateRequest,
    ctx: AuthContext = Depends(require_scope("watchlists:write")),
):
    try:
        wl = await watchlist_service.create_user_watchlist(ctx.user_id, body)
        return JSONResponse({"success": True, "message": "Watchlist created.", "watchlist": wl}, status_code=201)
    except watchlist_service.QuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/watchlists/{watchlist_id}", summary="Get watchlist details")
async def api_get_watchlist(
    watchlist_id: str,
    ctx: AuthContext = Depends(require_scope("watchlists:read")),
):
    wl = database.get_watchlist(watchlist_id, ctx.user_id)
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    return _ok({"watchlist": wl})


@router.patch("/watchlists/{watchlist_id}", summary="Update watchlist settings")
async def api_update_watchlist(
    watchlist_id: str,
    body: WatchlistUpdateRequest,
    ctx: AuthContext = Depends(require_scope("watchlists:write")),
):
    patch = body.model_dump(exclude_none=True)
    if patch.get("is_active") is True:
        patch["consecutive_failures"] = 0
        patch["last_error"] = None
    updated = database.update_watchlist(watchlist_id, ctx.user_id, patch)
    if not updated:
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    return _ok({"watchlist": updated})


@router.delete("/watchlists/{watchlist_id}", summary="Delete a watchlist")
async def api_delete_watchlist(
    watchlist_id: str,
    ctx: AuthContext = Depends(require_scope("watchlists:write")),
):
    if not database.delete_watchlist(watchlist_id, ctx.user_id):
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    return _ok({"deleted": True, "watchlist_id": watchlist_id})


@router.post("/watchlists/{watchlist_id}/run-now", summary="Trigger immediate watchlist scan")
async def api_run_watchlist_now(
    watchlist_id: str,
    sync: bool = Query(False),
    ctx: AuthContext = Depends(require_scope("watchlists:write")),
):
    wl = database.get_watchlist(watchlist_id, ctx.user_id)
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist not found.")
    if sync:
        res = await watchlist_service.execute_watchlist_run(watchlist_id, triggered_by="manual")
        return _ok({"result": res})
    job_id = await enqueue_watchlist_run(watchlist_id)
    return JSONResponse({"success": True, "message": "Watchlist run queued.", "job_id": job_id}, status_code=202)


@router.get("/alerts/channels", summary="List configured alert channels")
async def api_list_alert_channels(ctx: AuthContext = Depends(require_scope("alerts:read"))):
    rows = database.list_alert_channels(ctx.user_id)
    return _ok({"channels": [_safe_channel_response(r) for r in rows]})


@router.post("/alerts/channels", status_code=201, summary="Create an alert channel")
async def api_create_alert_channel(
    body: AlertChannelCreateRequest,
    ctx: AuthContext = Depends(require_scope("alerts:write")),
):
    from datetime import datetime, timezone
    import uuid as _uuid

    cfg = dict(body.config or {})
    hint = ""
    if body.channel_type == "email":
        hint = mask_secret(str(cfg["to_email"]), visible=8)
    else:
        url = str(cfg.get("url") or cfg.get("webhook_url") or "")
        try:
            alert_service.validate_outbound_url(url)
        except alert_service.SSRFBlockedError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        hint = mask_secret(url, visible=16)

    aad = build_channel_aad(ctx.user_id, body.channel_type)
    enc_cfg = encrypt_secret(json.dumps(cfg), aad=aad)

    raw_secret = None
    enc_secret = None
    if body.channel_type == "webhook":
        raw_secret = (body.signing_secret or "").strip() or generate_webhook_secret()
        enc_secret = encrypt_secret(raw_secret, aad=aad)

    now_iso = datetime.now(timezone.utc).isoformat()
    row = database.create_alert_channel({
        "id": str(_uuid.uuid4()),
        "user_id": ctx.user_id,
        "name": body.name,
        "channel_type": body.channel_type,
        "encrypted_config": enc_cfg,
        "config_hint": hint,
        "encrypted_signing_secret": enc_secret,
        "is_active": body.is_active,
        "last_tested_at": None,
        "last_test_status": None,
        "created_at": now_iso,
        "updated_at": now_iso,
    })
    return JSONResponse(
        {
            "success": True,
            "message": "Alert channel created.",
            "channel": _safe_channel_response(row),
            **({"signing_secret": raw_secret} if raw_secret else {}),
        },
        status_code=201,
    )


@router.patch("/alerts/channels/{channel_id}", summary="Update an alert channel")
async def api_update_alert_channel(
    channel_id: str,
    body: AlertChannelUpdateRequest,
    ctx: AuthContext = Depends(require_scope("alerts:write")),
):
    existing = database.get_alert_channel(channel_id, ctx.user_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Alert channel not found.")

    ctype = existing["channel_type"]
    aad = build_channel_aad(ctx.user_id, ctype)
    patch: dict = {}
    if body.name is not None:
        patch["name"] = body.name
    if body.is_active is not None:
        patch["is_active"] = body.is_active
    if body.config is not None:
        if ctype != "email":
            url = str(body.config.get("url") or body.config.get("webhook_url") or "")
            try:
                alert_service.validate_outbound_url(url)
            except alert_service.SSRFBlockedError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            patch["config_hint"] = mask_secret(url, visible=16)
        else:
            patch["config_hint"] = mask_secret(str(body.config.get("to_email", "")), visible=8)
        patch["encrypted_config"] = encrypt_secret(json.dumps(body.config), aad=aad)

    new_secret = None
    if body.rotate_signing_secret and ctype == "webhook":
        new_secret = generate_webhook_secret()
        patch["encrypted_signing_secret"] = encrypt_secret(new_secret, aad=aad)

    updated = database.update_alert_channel(channel_id, ctx.user_id, patch)
    return _ok({
        "channel": _safe_channel_response(updated or existing),
        **({"signing_secret": new_secret} if new_secret else {}),
    })


@router.delete("/alerts/channels/{channel_id}", summary="Delete an alert channel")
async def api_delete_alert_channel(
    channel_id: str,
    ctx: AuthContext = Depends(require_scope("alerts:write")),
):
    if not database.delete_alert_channel(channel_id, ctx.user_id):
        raise HTTPException(status_code=404, detail="Alert channel not found.")
    return _ok({"deleted": True, "channel_id": channel_id})


@router.post("/alerts/channels/{channel_id}/test", summary="Send a test ping to an alert channel")
async def api_test_alert_channel(
    channel_id: str,
    ctx: AuthContext = Depends(require_scope("alerts:write")),
):
    try:
        delivery = await alert_service.send_test_channel_ping(ctx.user_id, channel_id)
        return _ok({"delivery": delivery})
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/alerts/deliveries", summary="List alert delivery logs")
async def api_list_alert_deliveries(
    channel_id: Optional[str] = Query(None),
    watchlist_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    ctx: AuthContext = Depends(require_scope("alerts:read")),
):
    rows = database.list_alert_deliveries(
        ctx.user_id, channel_id=channel_id, watchlist_id=watchlist_id, limit=limit
    )
    return _ok({"deliveries": rows})


@router.get("/developer/api-keys", summary="List personal API keys")
async def api_list_developer_keys(ctx: AuthContext = Depends(require_scope("developer:manage"))):
    rows = database.list_api_keys(ctx.user_id)
    return _ok({"api_keys": [_safe_api_key_response(r) for r in rows]})


@router.post("/developer/api-keys", status_code=201, summary="Create a personal API key")
async def api_create_developer_key(
    body: ApiKeyCreateRequest,
    ctx: AuthContext = Depends(require_scope("developer:manage")),
):
    from datetime import datetime, timedelta, timezone
    import uuid as _uuid

    if database.count_active_api_keys(ctx.user_id) >= settings.api_key_max_per_user:
        raise HTTPException(status_code=429, detail="Maximum active API keys limit reached.")

    invalid_scopes = [s for s in body.scopes if s not in ALL_API_SCOPES]
    if invalid_scopes:
        raise HTTPException(status_code=400, detail=f"Invalid scopes: {', '.join(invalid_scopes)}")

    raw_key, prefix, key_hash = generate_api_key()
    now = datetime.now(timezone.utc)
    expires_at = (
        (now + timedelta(days=body.expires_in_days)).isoformat()
        if body.expires_in_days
        else None
    )
    row = database.create_api_key({
        "id": str(_uuid.uuid4()),
        "user_id": ctx.user_id,
        "name": body.name,
        "key_prefix": prefix,
        "key_hash": key_hash,
        "scopes": body.scopes,
        "last_used_at": None,
        "expires_at": expires_at,
        "revoked_at": None,
        "created_at": now.isoformat(),
    })
    return JSONResponse(
        {
            "success": True,
            "message": "API key created.",
            "key": _safe_api_key_response(row),
            "api_key": raw_key,
        },
        status_code=201,
    )


@router.delete("/developer/api-keys/{key_id}", summary="Revoke a personal API key")
async def api_revoke_developer_key(
    key_id: str,
    ctx: AuthContext = Depends(require_scope("developer:manage")),
):
    if not database.revoke_api_key(key_id, ctx.user_id):
        raise HTTPException(status_code=404, detail="API key not found.")
    return _ok({"revoked": True, "key_id": key_id})


@router.get("/settings/byok", summary="List BYOK provider key statuses")
async def api_list_byok(ctx: AuthContext = Depends(require_scope("byok:manage"))):
    rows = {r["provider"]: r for r in database.list_user_provider_keys(ctx.user_id)}
    statuses = []
    for prov in provider_context.ALL_BYOK_PROVIDERS:
        r = rows.get(prov)
        statuses.append({
            "provider": prov,
            "configured": bool(r),
            "key_hint": r.get("key_hint") if r else None,
            "is_active": bool(r.get("is_active", True)) if r else False,
            "last_verified_at": r.get("last_verified_at") if r else None,
            "last_verify_status": r.get("last_verify_status") if r else None,
            "last_verify_message": r.get("last_verify_message") if r else None,
        })
    return _ok({"providers": statuses})


@router.put("/settings/byok/{provider}", summary="Store or rotate an encrypted BYOK key")
async def api_upsert_byok(
    provider: str,
    body: ByokUpsertRequest,
    ctx: AuthContext = Depends(require_scope("byok:manage")),
):
    from datetime import datetime, timezone
    import uuid as _uuid

    if provider not in provider_context.ALL_BYOK_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {provider}")

    raw_key = body.api_key.strip()
    enc = encrypt_secret(raw_key, aad=build_byok_aad(ctx.user_id, provider))
    hint = mask_secret(raw_key)
    now_iso = datetime.now(timezone.utc).isoformat()
    database.upsert_user_provider_key({
        "id": str(_uuid.uuid4()),
        "user_id": ctx.user_id,
        "provider": provider,
        "encrypted_key": enc,
        "key_hint": hint,
        "is_active": True,
        "last_verified_at": None,
        "last_verify_status": None,
        "last_verify_message": None,
        "created_at": now_iso,
        "updated_at": now_iso,
    })
    return _ok({"provider": provider, "configured": True, "key_hint": hint})


@router.delete("/settings/byok/{provider}", summary="Delete a BYOK provider key")
async def api_delete_byok(
    provider: str,
    ctx: AuthContext = Depends(require_scope("byok:manage")),
):
    if provider not in provider_context.ALL_BYOK_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {provider}")
    database.delete_user_provider_key(ctx.user_id, provider)
    return _ok({"provider": provider, "configured": False})


@router.post("/settings/byok/{provider}/verify", summary="Verify a stored BYOK key live")
async def api_verify_byok(
    provider: str,
    ctx: AuthContext = Depends(require_scope("byok:manage")),
):
    from datetime import datetime, timezone

    if provider not in provider_context.ALL_BYOK_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: {provider}")
    row = database.get_user_provider_key(ctx.user_id, provider)
    if not row:
        raise HTTPException(status_code=404, detail="Provider key not configured.")

    raw_key = decrypt_secret(row["encrypted_key"], aad=build_byok_aad(ctx.user_id, provider))
    valid, msg = await provider_context.verify_provider_key(provider, raw_key)
    status = "valid" if valid else "invalid"
    database.update_user_provider_verify_status(ctx.user_id, provider, status, msg)
    return _ok({
        "provider": provider,
        "valid": valid,
        "status": status,
        "message": msg,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    })
