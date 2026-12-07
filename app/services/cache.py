"""
Async TTL Caching Layer — Redis primary (when REDIS_URL is configured)
with automatic in-memory TTLCache fallback.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from contextvars import ContextVar
import hashlib
import json
import time
from typing import Any, Awaitable, Callable, Optional, TypeVar

from app.config import settings

T = TypeVar("T")


class CacheBackend(ABC):
    @abstractmethod
    async def get(self, key: str) -> Optional[Any]:
        ...

    @abstractmethod
    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        ...


class InMemoryTTLCache(CacheBackend):
    def __init__(self, max_entries: int = 2000) -> None:
        self._store: dict[str, tuple[float, str]] = {}
        self._lock = asyncio.Lock()
        self._max_entries = max_entries

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, raw = item
            if time.monotonic() >= expires_at:
                del self._store[key]
                return None
            try:
                return json.loads(raw)
            except Exception:
                return None

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        effective_ttl = ttl if ttl is not None else settings.cache_ttl_seconds
        if effective_ttl <= 0:
            return
        try:
            encoded = json.dumps(value)
        except TypeError:
            return
        expires_at = time.monotonic() + float(effective_ttl)
        async with self._lock:
            if len(self._store) >= self._max_entries and key not in self._store:
                # Evict oldest inserted key
                oldest_key = next(iter(self._store))
                del self._store[oldest_key]
            self._store[key] = (expires_at, encoded)

    async def delete(self, key: str) -> None:
        async with self._lock:
            self._store.pop(key, None)


class RedisCache(CacheBackend):
    def __init__(self, redis_url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(redis_url, decode_responses=True)
        self._fallback = InMemoryTTLCache()

    async def get(self, key: str) -> Optional[Any]:
        try:
            raw = await self._client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as exc:
            print(f"[Cache/Redis] GET failed, falling back to memory: {exc}")
            return await self._fallback.get(key)

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        effective_ttl = ttl if ttl is not None else settings.cache_ttl_seconds
        if effective_ttl <= 0:
            return
        try:
            encoded = json.dumps(value)
        except TypeError:
            return
        try:
            await self._client.set(key, encoded, ex=int(effective_ttl))
        except Exception as exc:
            print(f"[Cache/Redis] SET failed, falling back to memory: {exc}")
            await self._fallback.set(key, value, ttl=ttl)

    async def delete(self, key: str) -> None:
        try:
            await self._client.delete(key)
        except Exception:
            pass
        await self._fallback.delete(key)


_cache_instance: Optional[CacheBackend] = None
_force_refresh_ctx: ContextVar[bool] = ContextVar("force_refresh", default=False)


def set_force_refresh(enabled: bool):
    return _force_refresh_ctx.set(enabled)


def reset_force_refresh(token) -> None:
    _force_refresh_ctx.reset(token)


def get_cache() -> CacheBackend:
    global _cache_instance
    if _cache_instance is not None:
        return _cache_instance
    if settings.redis_url and settings.redis_url.strip():
        try:
            _cache_instance = RedisCache(settings.redis_url.strip())
            return _cache_instance
        except Exception as exc:
            print(f"[Cache] Redis init failed ({exc}); using InMemoryTTLCache.")
    _cache_instance = InMemoryTTLCache()
    return _cache_instance


def make_cache_key(service: str, target: str) -> str:
    norm = target.strip().lower()
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
    return f"np:{service}:{digest}"


async def cached_call(
    service: str,
    target: str,
    fn: Callable[[], Awaitable[T]],
    *,
    ttl: Optional[int] = None,
    serialize: Optional[Callable[[T], Any]] = None,
    deserialize: Optional[Callable[[Any], T]] = None,
    should_cache: Optional[Callable[[T], bool]] = None,
    force_refresh: Optional[bool] = None,
) -> T:
    """
    Check cache for (service, target). On miss (or force_refresh), execute fn()
    and cache non-empty result.
    """
    bypass = force_refresh if force_refresh is not None else _force_refresh_ctx.get()
    cache = get_cache()
    key = make_cache_key(service, target)
    if not bypass:
        hit = await cache.get(key)
        if hit is not None:
            return deserialize(hit) if deserialize else hit

    result = await fn()
    cacheable = (
        should_cache(result)
        if should_cache is not None
        else (result is not None and result != [] and result != {})
    )
    if cacheable:
        to_store = serialize(result) if serialize else result
        await cache.set(key, to_store, ttl=ttl)
    return result
