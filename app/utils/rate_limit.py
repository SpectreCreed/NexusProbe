"""
Sliding-Window Rate Limiter (Phase 4).
Uses Redis sorted sets when REDIS_URL is configured, with automatic
in-memory sliding-window fallback.
"""
from __future__ import annotations

import asyncio
from collections import deque
import time
from typing import Optional

from fastapi import HTTPException, Request

from app.config import settings

_mem_windows: dict[str, deque[float]] = {}
_mem_lock = asyncio.Lock()
_redis_client = None


def _get_redis():
    global _redis_client
    if _redis_client is None and settings.redis_url and settings.redis_url.strip():
        try:
            import redis.asyncio as aioredis

            _redis_client = aioredis.from_url(settings.redis_url.strip(), decode_responses=True)
        except Exception:
            _redis_client = None
    return _redis_client


def _extract_client_key(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first_ip = xff.split(",")[0].strip()
        if first_ip:
            return f"ip:{first_ip}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


async def check_rate_limit(key: str, limit_per_minute: Optional[int] = None) -> tuple[bool, int]:
    """
    Return (allowed, retry_after_seconds) for the given rate-limit key.
    """
    limit = limit_per_minute if limit_per_minute is not None else settings.rate_limit_per_minute
    if limit <= 0:
        return True, 0

    now = time.time()
    window_start = now - 60.0

    r = _get_redis()
    if r is not None:
        try:
            rkey = f"np:rl:{key}"
            pipe = r.pipeline()
            pipe.zremrangebyscore(rkey, 0, window_start)
            pipe.zcard(rkey)
            pipe.zadd(rkey, {f"{now}:{id(pipe)}": now})
            pipe.expire(rkey, 60)
            _, count, _, _ = await pipe.execute()
            if int(count) >= limit:
                return False, 60
            return True, 0
        except Exception:
            pass

    async with _mem_lock:
        dq = _mem_windows.get(key)
        if dq is None:
            dq = deque()
            _mem_windows[key] = dq
        while dq and dq[0] <= window_start:
            dq.popleft()
        if len(dq) >= limit:
            retry_after = max(1, int(60 - (now - dq[0])) + 1)
            return False, retry_after
        dq.append(now)
        return True, 0


async def reset_rate_limits() -> None:
    """Clear in-memory rate-limit windows (used by tests)."""
    async with _mem_lock:
        _mem_windows.clear()


async def enforce_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing per-user / per-IP sliding-window rate limits."""
    key = _extract_client_key(request)
    allowed, retry_after = await check_rate_limit(key)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
