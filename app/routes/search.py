"""
Search routes — handles email submission, OSINT triggering, status polling, and result rendering.
"""
from __future__ import annotations
import re
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app import database
from app.models import SearchCreate, SearchType
from app.services.optout import is_opted_out
from app.services.osint_runner import run_osint
from app.utils.auth import extract_user_id, verify_search_access

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Landing page with search input."""
    recent = database.get_all_searches(limit=5)
    return templates.TemplateResponse("index.html", {
        "request": request,
        "recent_searches": recent,
    })


@router.post("/search", response_class=HTMLResponse)
async def submit_search(
    request: Request,
    background_tasks: BackgroundTasks,
    email: Optional[str] = Form(None),
    query: Optional[str] = Form(None),
    target_type: Optional[str] = Form(None),
):
    """Accept an email, username, or name, create a search record, kick off the OSINT job."""
    try:
        parsed_type = SearchType(target_type) if target_type else None
        validated = SearchCreate(email=email, query=query, target_type=parsed_type)
    except Exception as exc:
        return templates.TemplateResponse("partials/_error_banner.html", {
            "request": request,
            "message": str(exc),
        })

    target = validated.query or ""
    resolved_type = validated.target_type or SearchType.EMAIL
    if await is_opted_out(target):
        raise HTTPException(status_code=451, detail="Target has opted out of searches.")
    display_label = f"@{target}" if resolved_type == SearchType.USERNAME else target

    # Create search record
    user_id = extract_user_id(request)
    record = database.create_search(user_id=user_id, email=display_label)
    search_id = record["id"]

    # Queue background OSINT job (2-arg call for EMAIL preserves compatibility)
    if resolved_type == SearchType.EMAIL:
        background_tasks.add_task(run_osint, search_id, target)
    else:
        background_tasks.add_task(run_osint, search_id, target, resolved_type)

    # Immediately return the status/loading partial that will poll for results
    return templates.TemplateResponse("partials/_status_banner.html", {
        "request": request,
        "search_id": search_id,
        "email": display_label,
        "status": "processing",
    })


@router.get("/search/{search_id}/status")
async def search_status(request: Request, search_id: str):
    """
    HTMX polling endpoint. Returns JSON status or the full dashboard partial
    when results are ready.
    """
    user_id = extract_user_id(request)
    record = verify_search_access(database.get_search(search_id), user_id)

    status = record.get("status", "pending")

    if status in ("pending", "processing"):
        # Still running — return the loading banner (HTMX will re-poll)
        return templates.TemplateResponse("partials/_status_banner.html", {
            "request": request,
            "search_id": search_id,
            "email": record.get("email", ""),
            "status": status,
        })

    if status == "failed":
        return templates.TemplateResponse("partials/_error_banner.html", {
            "request": request,
            "message": record.get("error_message") or "OSINT scan failed. Please try again.",
        })

    # Completed — redirect to full dashboard via HTMX header
    from fastapi import Response
    return Response(headers={"HX-Redirect": f"/search/{search_id}"})


@router.get("/search/{search_id}", response_class=HTMLResponse)
async def search_result(request: Request, search_id: str):
    """Full results dashboard page."""
    user_id = extract_user_id(request)
    record = verify_search_access(database.get_search(search_id), user_id)

    status = record.get("status", "pending")
    results = record.get("results") or {}

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "search_id": search_id,
        "email": record.get("email", ""),
        "status": status,
        "results": results,
    })
