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


def limit_payload(payload: Any, max_chars: int) -> Any:
    """Return *payload* unchanged when it fits, otherwise a smaller form of it.

    Geometry is dropped first because it dominates payload size and a model
    rarely needs raw coordinate rings; feature counts and properties survive.
    """
    if len(_dumps(payload)) <= max_chars:
        return payload

    stripped = _strip_geometry(payload)
    if len(_dumps(stripped)) <= max_chars:
        return {
            "_note": "Coordinates omitted to fit the tool result limit.",
            "data": stripped,
        }

    preview = _dumps(stripped)[: max_chars // 2]
    return {
        "_note": (
            "Result too large for this client and truncated. Narrow the request "
            "(smaller polygon, fewer categories, lower limit) to get complete data."
        ),
        "preview": preview,
    }
