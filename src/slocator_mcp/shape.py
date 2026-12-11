"""Keep tool results inside MCP client size limits.

Hosted Claude caps a tool result near 150k characters and Claude Code near 25k
tokens; other clients are tighter still. GeoJSON payloads exceed both, so large
results are reduced before they reach the model.
"""

from __future__ import annotations

import json
from typing import Any

_GEOMETRY_KEYS = frozenset({"coordinates", "geometries", "bbox"})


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


_ITEM_KEYS = ("places", "districts", "features")


def reconcile_completeness(value: Any) -> Any:
    """Make ``complete``/``returned_count`` agree with the data present.

    Tools set these by hand today, and a shortening step can leave them
    describing a longer list. This runs last, so a reply can never claim
    completeness it does not have.
    """
    if isinstance(value, dict):
        out = {key: reconcile_completeness(item) for key, item in value.items()}
        for key in _ITEM_KEYS:
            items = out.get(key)
            if not isinstance(items, list):
                continue
            if isinstance(out.get("returned_count"), int):
                out["returned_count"] = len(items)
            if "complete" in out:
                total = out.get("total_count")
                upstream_complete = out.get("dataset_complete", True)
                out["complete"] = bool(upstream_complete) and (
                    not isinstance(total, int) or len(items) >= total
                )
            break
        return out
    if isinstance(value, list):
        return [reconcile_completeness(item) for item in value]
    return value


def _max_list_len(value: Any) -> int:
    """Longest list anywhere in the payload — the upper bound to search."""
    if isinstance(value, dict):
        return max((_max_list_len(item) for item in value.values()), default=0)
    if isinstance(value, list):
        return max([len(value), *(_max_list_len(item) for item in value)])
    return 0


def _annotate(payload: Any, note: str) -> Any:
    """Report reduction without changing the payload's shape.

    A dict keeps its own keys and gains ``truncated``/``_note``; anything else
    is wrapped. Swapping the whole envelope would make a truncated reply
    structurally different from a complete one, which clients cannot detect.
    """
    if isinstance(payload, dict):
        return {**payload, "truncated": True, "_note": note}
    return {"_note": note, "truncated": True, "data": payload}


def _truncation_note(dropped: int) -> str:
    return (
        f"Truncated to fit the server's result limit: {dropped} list items "
        "dropped. Narrow the request (smaller area, fewer categories, lower "
        "limit) for complete data."
    )


def limit_payload(payload: Any, max_chars: int) -> Any:
    """Return *payload* unchanged when it fits, otherwise a smaller form of it.

    Geometry is dropped first because it dominates payload size and a model
    rarely needs raw coordinate rings. If that is still too big, the largest
    number of list items that fits is *searched for* rather than stepped in
    fixed jumps, so asking for more data never returns less. Every size check
    measures the finished payload, note included.
    """
    if len(_dumps(payload)) <= max_chars:
        return payload

    stripped = _strip_geometry(payload)
    annotated = _annotate(stripped, "Coordinates omitted to fit the result limit.")
    if len(_dumps(annotated)) <= max_chars:
        return annotated

    low, high = 1, _max_list_len(stripped)
    best: Any = None
    while low <= high:
        cap = (low + high) // 2
        dropped = [0]
        candidate = _annotate(
            _cap_lists(stripped, cap, dropped), _truncation_note(dropped[0])
        )
        if len(_dumps(candidate)) <= max_chars:
            best = candidate
            low = cap + 1
        else:
            high = cap - 1

    if best is None:
        return _annotate(
            {},
            "Result is too large to return even in reduced form. Narrow the "
            "request (smaller area, fewer categories, lower limit).",
        )
    return best