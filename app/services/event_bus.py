"""
In-Memory SSE Event Bus — per-search_id pub/sub with replay buffer.
Ensures late-connecting or refreshing clients receive prior Wave 1/2 events
before streaming live updates.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import time
from typing import Any, AsyncIterator, Optional

from app.config import settings


@dataclass
class SSEMessage:
    seq: int
    event: str
    data: dict[str, Any]
    timestamp: float


class SearchChannel:
    def __init__(self) -> None:
        self.history: list[SSEMessage] = []
        self.subscribers: set[asyncio.Queue[Optional[SSEMessage]]] = set()
        self.closed: bool = False
        self.closed_at: Optional[float] = None
        self._next_seq: int = 1


class SearchEventBus:
    def __init__(self) -> None:
        self._channels: dict[str, SearchChannel] = {}
        self._redis = None

    def _get_redis(self):
        if self._redis is None and settings.redis_url and settings.redis_url.strip():
            try:
                import redis.asyncio as aioredis

                self._redis = aioredis.from_url(settings.redis_url.strip(), decode_responses=True)
            except Exception:
                self._redis = None
        return self._redis

    def _publish_redis_async(self, search_id: str, msg: SSEMessage, closed: bool = False) -> None:
        r = self._get_redis()
        if r is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        payload = json.dumps(
            {
                "seq": msg.seq,
                "event": msg.event,
                "data": msg.data,
                "timestamp": msg.timestamp,
                "closed": closed,
            }
        )

        async def _send():
            try:
                await r.publish(f"nexus:scan:{search_id}", payload)
            except Exception:
                pass

        loop.create_task(_send())

    def _get_or_create(self, search_id: str) -> SearchChannel:
        ch = self._channels.get(search_id)
        if ch is None:
            ch = SearchChannel()
            self._channels[search_id] = ch
        return ch

    def has_channel(self, search_id: str) -> bool:
        return search_id in self._channels

    def publish(self, search_id: str, event: str, data: dict[str, Any]) -> SSEMessage:
        ch = self._get_or_create(search_id)
        msg = SSEMessage(
            seq=ch._next_seq,
            event=event,
            data=data,
            timestamp=time.time(),
        )
        ch._next_seq += 1
        ch.history.append(msg)
        self._publish_redis_async(search_id, msg, closed=False)

        for q in list(ch.subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass
        return msg

    def complete(self, search_id: str, final_stage: str, payload: dict[str, Any]) -> None:
        ch = self._get_or_create(search_id)
        msg = self.publish(search_id, "stage", {"stage": final_stage, **payload})
        ch.closed = True
        ch.closed_at = time.monotonic()
        self._publish_redis_async(search_id, msg, closed=True)
        for q in list(ch.subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(None)
            except asyncio.QueueFull:
                pass

    def reopen(self, search_id: str) -> int:
        ch = self._get_or_create(search_id)
        ch.closed = False
        ch.closed_at = None
        return ch._next_seq

    async def subscribe(
        self,
        search_id: str,
        since_seq: int = 0,
    ) -> AsyncIterator[SSEMessage]:
        ch = self._get_or_create(search_id)

        # Replay buffered messages starting from since_seq
        for msg in list(ch.history):
            if msg.seq >= since_seq:
                yield msg

        if ch.closed:
            return

        last_replayed = ch.history[-1].seq if ch.history else 0
        q: asyncio.Queue[Optional[SSEMessage]] = asyncio.Queue(maxsize=200)
        ch.subscribers.add(q)
        try:
            while True:
                msg = await q.get()
                if msg is None:
                    break
                if msg.seq <= last_replayed:
                    continue
                yield msg
        finally:
            ch.subscribers.discard(q)

    def cleanup_expired(self, ttl_seconds: int) -> int:
        now = time.monotonic()
        expired = [
            sid
            for sid, ch in self._channels.items()
            if ch.closed and ch.closed_at is not None and (now - ch.closed_at) > ttl_seconds
        ]
        for sid in expired:
            del self._channels[sid]
        return len(expired)


event_bus = SearchEventBus()
