"""
ARQ Background Worker & Job Enqueue Dispatcher (Phase A).
Uses Redis + ARQ when REDIS_URL is configured; falls back to asyncio.create_task
in local/in-memory development mode.
"""
from __future__ import annotations

import asyncio
from typing import Any, Optional
from urllib.parse import urlparse

from app import database
from app.config import settings


def _parse_redis_settings(redis_url: str):
    """Build arq.connections.RedisSettings from a REDIS_URL string."""
    from arq.connections import RedisSettings

    parsed = urlparse(redis_url)
    db = 0
    if parsed.path and len(parsed.path) > 1:
        try:
            db = int(parsed.path.lstrip("/"))
        except ValueError:
            db = 0
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        password=parsed.password,
        database=db,
        ssl=parsed.scheme == "rediss",
    )


async def run_bulk_batch_task(ctx: dict[str, Any], job_id: str, batch_id: str) -> dict[str, Any]:
    """ARQ task executing a bulk OSINT batch and updating background_jobs."""
    from app.services.bulk_service import get_bulk_batch, run_bulk_batch

    await database.update_background_job(job_id, status="running")
    try:
        await run_bulk_batch(batch_id)
        batch = get_bulk_batch(batch_id)
        completed = batch.completed if batch else 0
        total = batch.total if batch else 0
        await database.update_background_job(
            job_id,
            status="completed",
            progress_current=completed,
            progress_total=total,
            result_ref={"batch_id": batch_id},
        )
        return {"batch_id": batch_id, "completed": completed, "total": total}
    except Exception as exc:
        await database.update_background_job(job_id, status="failed", error_message=str(exc))
        raise


async def run_pivot_deep_scan_task(
    ctx: dict[str, Any],
    job_id: str,
    search_id: str,
    pivots: list[dict[str, Any]],
    stream_from_seq: int = 1,
) -> dict[str, Any]:
    """ARQ task executing a pivot deep scan and updating background_jobs."""
    from app.services.osint_runner import run_pivot_deep_scan

    await database.update_background_job(job_id, status="running", progress_total=len(pivots))
    try:
        await run_pivot_deep_scan(search_id, pivots, stream_from_seq=stream_from_seq)
        await database.update_background_job(
            job_id,
            status="completed",
            progress_current=len(pivots),
            progress_total=len(pivots),
            result_ref={"search_id": search_id},
        )
        return {"search_id": search_id, "pivots": len(pivots)}
    except Exception as exc:
        await database.update_background_job(job_id, status="failed", error_message=str(exc))
        raise


async def run_graph_pivot_task(
    ctx: dict[str, Any],
    job_id: str,
    search_id: str,
    node_id: str,
    node_type: str,
    value: str,
    depth: int,
) -> dict[str, Any]:
    """ARQ task executing an interactive graph pivot and emitting graph_delta."""
    from app.services.pivot_guard import run_graph_pivot_scan

    return await run_graph_pivot_scan(
        search_id=search_id,
        node_id=node_id,
        node_type=node_type,
        value=value,
        depth=depth,
        job_id=job_id,
    )


_arq_pool = None


async def get_arq_pool():
    """Return a cached ARQ Redis pool when REDIS_URL is configured and arq is installed."""
    global _arq_pool
    if not settings.redis_url or not settings.redis_url.strip():
        return None
    if _arq_pool is None:
        try:
            from arq import create_pool

            _arq_pool = await create_pool(_parse_redis_settings(settings.redis_url.strip()))
        except Exception as exc:
            print(f"[Worker/ARQ] Redis pool unavailable, using local asyncio fallback: {exc}")
            _arq_pool = None
    return _arq_pool


async def run_graph_pivot_task(
    ctx: dict[str, Any],
    job_id: str,
    search_id: str,
    node_id: str,
    node_type: str,
    value: str,
    depth: int,
) -> dict[str, Any]:
    """ARQ task executing an interactive graph pivot and emitting graph_delta."""
    from app.services.pivot_guard import run_graph_pivot_scan

    return await run_graph_pivot_scan(
        search_id=search_id,
        node_id=node_id,
        node_type=node_type,
        value=value,
        depth=depth,
        job_id=job_id,
    )


async def enqueue_background_job(
    job_type: str,
    user_id: Optional[str],
    payload: dict[str, Any],
    progress_total: int = 0,
) -> dict[str, Any]:
    """Create a persistent background_jobs record and dispatch via ARQ or asyncio."""
    job = await database.create_background_job(
        user_id=user_id,
        job_type=job_type,
        payload=payload,
        progress_total=progress_total,
    )
    job_id = job["id"]

    pool = await get_arq_pool()
    if pool is not None:
        try:
            if job_type == "bulk_scan":
                await pool.enqueue_job("run_bulk_batch_task", job_id, payload["batch_id"])
                return job
            if job_type == "deep_pivot":
                await pool.enqueue_job(
                    "run_pivot_deep_scan_task",
                    job_id,
                    payload["search_id"],
                    payload["pivots"],
                    payload.get("stream_from_seq", 1),
                )
                return job
            if job_type == "graph_pivot":
                await pool.enqueue_job(
                    "run_graph_pivot_task",
                    job_id,
                    payload["search_id"],
                    payload["node_id"],
                    payload["node_type"],
                    payload["value"],
                    payload.get("depth", 1),
                )
                return job
        except Exception as exc:
            print(f"[Worker/ARQ] Enqueue failed, falling back to local task: {exc}")

    # Local asyncio fallback
    if job_type == "bulk_scan":
        asyncio.create_task(run_bulk_batch_task({}, job_id, payload["batch_id"]))
    elif job_type == "deep_pivot":
        asyncio.create_task(
            run_pivot_deep_scan_task(
                {},
                job_id,
                payload["search_id"],
                payload["pivots"],
                payload.get("stream_from_seq", 1),
            )
        )
    elif job_type == "graph_pivot":
        asyncio.create_task(
            run_graph_pivot_task(
                {},
                job_id,
                payload["search_id"],
                payload["node_id"],
                payload["node_type"],
                payload["value"],
                payload.get("depth", 1),
            )
        )
    return job


async def run_due_watchlists_task(ctx: dict[str, Any]) -> dict[str, Any]:
    from app.services.watchlist_service import run_due_watchlists

    return await run_due_watchlists(limit=settings.watchlist_cron_batch_size)


async def run_single_watchlist_task(
    ctx: dict[str, Any], watchlist_id: str, triggered_by: str = "manual"
) -> dict[str, Any]:
    from app.services.watchlist_service import execute_watchlist_run

    return await execute_watchlist_run(watchlist_id, triggered_by=triggered_by)


async def enqueue_watchlist_run(watchlist_id: str) -> str:
    pool = await get_arq_pool()
    if pool is not None:
        try:
            job = await pool.enqueue_job("run_single_watchlist_task", watchlist_id, "manual")
            return str(job.job_id) if job else watchlist_id
        except Exception:
            pass
    from app.services.watchlist_service import execute_watchlist_run

    asyncio.create_task(execute_watchlist_run(watchlist_id, triggered_by="manual"))
    return watchlist_id


try:
    from arq.cron import cron as _arq_cron
    _WATCHLIST_CRON = [_arq_cron(run_due_watchlists_task, minute={0, 15, 30, 45})]
except Exception:
    _WATCHLIST_CRON = []


class WorkerSettings:
    functions = [
        run_bulk_batch_task,
        run_pivot_deep_scan_task,
        run_graph_pivot_task,
        run_due_watchlists_task,
        run_single_watchlist_task,
    ]
    cron_jobs = _WATCHLIST_CRON
    if settings.redis_url and settings.redis_url.strip():
        redis_settings = _parse_redis_settings(settings.redis_url.strip())
    max_jobs = 10
    job_timeout = 600
