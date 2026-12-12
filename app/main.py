"""
FastAPI application entry point.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routes import api as mobile_api
from app.routes import auth, bulk, reports, search
from app.services.event_bus import event_bus
from app.services.maigret_service import warm_up_maigret_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    print("=" * 60)
    print("  NexusProbe")
    print("=" * 60)
    print(f"  Supabase:  {'[OK] Connected' if settings.has_supabase else '[--] Not configured (in-memory mode)'}")
    print(f"  GitHub:    {'[OK] Token configured' if settings.has_github else '[--] No token configured'}")
    print(f"  Debug:     {settings.app_debug}")
    print("=" * 60)

    await warm_up_maigret_db()

    async def _cleanup_loop():
        while True:
            await asyncio.sleep(60)
            event_bus.cleanup_expired(settings.sse_channel_ttl_seconds)

    cleanup_task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="NexusProbe",
    description="Open Source Intelligence platform for email address investigation.",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allows the Flutter mobile app (and web dev tools) to reach the API.
# In production, replace "*" with your specific origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)

# Static files
static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Web routes (legacy HTML / HTMX — gated by ENABLE_LEGACY_TEMPLATES)
if settings.enable_legacy_templates:
    app.include_router(search.router)
    app.include_router(auth.router)
    app.include_router(reports.router)
    app.include_router(bulk.router)  # Phase 2: bulk CSV scan
else:
    @app.get("/", include_in_schema=False)
    async def _redirect_to_frontend():
        return RedirectResponse(url=settings.frontend_url, status_code=307)


@app.get("/health", tags=["system"])
async def health_check():
    """Lightweight health check endpoint."""
    return {
        "status": "ok",
        "redis_configured": bool(settings.redis_url),
        "supabase_configured": settings.has_supabase,
        "legacy_templates": settings.enable_legacy_templates,
    }


# JSON API (Next.js frontend & Flutter mobile app)
app.include_router(mobile_api.router)
