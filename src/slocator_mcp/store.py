"""Small JSON store for OAuth state.

The MCP authorization-server provider methods are coroutines, so this interface
is async as well.

``MemoryStateStore`` is process-local: dynamic client registrations and pending
authorization codes are lost on restart, and a second replica cannot see the
first one's registrations. That is the accepted default; set ``state_store_url``
in ``config.json`` to a Redis URL before running more than one replica.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Protocol


class StateStore(Protocol):
    async def get(self, namespace: str, key: str) -> dict[str, Any] | None: ...

    async def set(
        self, namespace: str, key: str, value: dict[str, Any], ttl: int | None = None
    ) -> None: ...

    async def delete(self, namespace: str, key: str) -> None: ...


class MemoryStateStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float | None, str]] = {}
        # A thread lock rather than an asyncio lock: tests may drive the store
        # from more than one event loop, and the critical sections are tiny.
        self._lock = threading.Lock()

    @staticmethod
    def _key(namespace: str, key: str) -> str:
        return f"{namespace}:{key}"

    async def get(self, namespace: str, key: str) -> dict[str, Any] | None:
        composite = self._key(namespace, key)
        with self._lock:
            item = self._data.get(composite)
            if item is None:
                return None
            expires_at, raw = item
            if expires_at is not None and expires_at <= time.time():
                del self._data[composite]
                return None
            return json.loads(raw)

    async def set(
        self, namespace: str, key: str, value: dict[str, Any], ttl: int | None = None
    ) -> None:
        expires_at = None if ttl is None else time.time() + ttl
        with self._lock:
            self._data[self._key(namespace, key)] = (
                expires_at,
                json.dumps(value, default=str),
            )

    async def delete(self, namespace: str, key: str) -> None:
        with self._lock:
            self._data.pop(self._key(namespace, key), None)


class RedisStateStore:
    def __init__(self, url: str) -> None:
        from redis import asyncio as redis_asyncio

        self._client = redis_asyncio.from_url(url, decode_responses=True)

    @staticmethod
    def _key(namespace: str, key: str) -> str:
        return f"slocator_mcp:{namespace}:{key}"

    async def get(self, namespace: str, key: str) -> dict[str, Any] | None:
        raw = await self._client.get(self._key(namespace, key))
        return None if raw is None else json.loads(raw)

    async def set(
        self, namespace: str, key: str, value: dict[str, Any], ttl: int | None = None
    ) -> None:
        await self._client.set(
            self._key(namespace, key), json.dumps(value, default=str), ex=ttl
        )

    async def delete(self, namespace: str, key: str) -> None:
        await self._client.delete(self._key(namespace, key))


def build_store(url: str) -> StateStore:
    return RedisStateStore(url) if url else MemoryStateStore()
