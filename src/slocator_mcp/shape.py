"""Keep tool results inside MCP client size limits.

Hosted Claude caps a tool result near 150k characters and Claude Code near 25k
tokens; other clients are tighter still. GeoJSON payloads exceed both, so large
results are reduced before they reach the model.
"""

from __future__ import annotations

import json
from typing import Any

_GEOMETRY_KEYS = frozenset({"coordinates", "geometries", "bbox"})
# Item counts to try when a payload must be squeezed, largest first so the
# most data survives.
_LIST_CAPS = (200, 50, 10, 3, 1)


def _strip_geometry(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "<geometry omitted>" if key in _GEOMETRY_KEYS else _strip_geometry(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_strip_geometry(item) for item in value]
    return value


def _dumps(value: Any) -> str:
    return json.dumps(value, default=str, ensure_ascii=False)


def _cap_lists(value: Any, cap: int, dropped: list[int]) -> Any:
    """Keep at most *cap* items per list, counting what was discarded.

    A shortened list must not keep counters describing the full one: a payload
    claiming ``returned_count: 196`` beside 50 rows is worse than one that is
    obviously truncated.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        shortened = False
        for key, item in value.items():
            trimmed = _cap_lists(item, cap, dropped)
            if (
                isinstance(item, list)
                and isinstance(trimmed, list)
                and len(trimmed) < len(item)
            ):
                shortened = True
            out[key] = trimmed
        if shortened:
            if "complete" in out:
                out["complete"] = False
            for key in ("places", "districts"):
                items = out.get(key)
                if isinstance(items, list) and isinstance(
                    out.get("returned_count"), int
                ):
                    out["returned_count"] = len(items)
                    break
        return out
    if isinstance(value, list):
        kept = value[:cap]
        dropped[0] += len(value) - len(kept)
        return [_cap_lists(item, cap, dropped) for item in kept]
    return value


def limit_payload(payload: Any, max_chars: int) -> Any:
    """Return *payload* unchanged when it fits, otherwise a smaller form of it.

    Geometry is dropped first because it dominates payload size and a model
    rarely needs raw coordinate rings; feature counts and properties survive.
    If that is still too big, list contents are dropped until the result fits.
    The reply is always valid JSON — a truncated JSON *string* cannot be
    parsed, so it would reach the model as noise.
    """
    if len(_dumps(payload)) <= max_chars:
        return payload

    stripped = _strip_geometry(payload)
    if len(_dumps(stripped)) <= max_chars:
        return {
            "_note": "Coordinates omitted to fit the tool result limit.",
            "data": stripped,
        }

    for cap in _LIST_CAPS:
        dropped = [0]
        shrunk = _cap_lists(stripped, cap, dropped)
        if len(_dumps(shrunk)) <= max_chars:
            return {
                "_note": (
                    f"Truncated to fit the server's result limit: {dropped[0]} "
                    "list items dropped. Narrow the request (smaller area, "
                    "fewer categories, lower limit) for complete data."
                ),
                "truncated": True,
                "data": shrunk,
            }

    return {
        "_note": (
            "Result is too large to return even in reduced form. Narrow the "
            "request (smaller area, fewer categories, lower limit)."
        ),
        "truncated": True,
    }