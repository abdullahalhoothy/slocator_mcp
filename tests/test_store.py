"""State store behaviour."""

from __future__ import annotations

from slocator_mcp.store import MemoryStateStore


async def test_set_get_delete() -> None:
    store = MemoryStateStore()
    assert await store.get("ns", "missing") is None

    await store.set("ns", "key", {"a": 1})
    assert await store.get("ns", "key") == {"a": 1}

    await store.delete("ns", "key")
    assert await store.get("ns", "key") is None


async def test_zero_ttl_expires_immediately() -> None:
    store = MemoryStateStore()
    await store.set("ns", "key", {"a": 1}, ttl=0)

    assert await store.get("ns", "key") is None


async def test_namespaces_are_isolated() -> None:
    store = MemoryStateStore()
    await store.set("clients", "key", {"v": 1})
    await store.set("codes", "key", {"v": 2})

    assert await store.get("clients", "key") == {"v": 1}
    assert await store.get("codes", "key") == {"v": 2}
