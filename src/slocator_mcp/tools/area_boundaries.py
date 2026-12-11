"""get_area_boundaries: usable outlines that feed the other tools.

Coordinates are never dropped to fit the result limit (that broke the
lookup -> boundary -> search chain). Instead the outline is progressively
simplified until it fits, and the response says so.
"""

from __future__ import annotations

import json
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import fetch_boundaries
from .geo import simplify_geometry

_TOLERANCES = (0.0, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1.0)


def _size(payload: Any) -> int:
    return len(json.dumps(payload, default=str, ensure_ascii=False))


def fit_boundaries(payload: dict[str, Any], max_chars: int) -> dict[str, Any]:
    """Simplify feature geometries until the payload fits *max_chars*."""
    if _size(payload) <= max_chars:
        return payload

    features = payload.get("features", []) or []
    for tolerance in _TOLERANCES[1:]:
        simplified = {
            **payload,
            "features": [
                {**f, "geometry": simplify_geometry(f.get("geometry") or {}, tolerance)}
                for f in features
            ],
            "_note": (
                "Boundary simplified to fit the result limit; "
                "use it for analysis/search, not surveying."
            ),
        }
        if _size(simplified) <= max_chars:
            return simplified

    # Nothing fits. Null geometry would look like a successful result and then
    # break every tool that consumes it, so refuse instead.
    raise ToolError(
        f"The outline for {len(features)} districts is too large to return "
        "even after simplification. Request fewer districts, or set "
        "dissolve=true to merge them into one outline."
    )


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Get Area Boundaries"))
    async def get_area_boundaries(
        district_ids: list[int],
        city_name: str,
        dissolve: bool = False,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Get district boundaries as GeoJSON coordinates.

        Accepts several district ids; set ``dissolve`` to merge them into a
        single outline that can be passed straight to analyze/find-places
        tools. Large outlines are simplified (and flagged) rather than
        truncated. If even that will not fit, the call fails rather than
        returning an outline without coordinates.
        """
        if not district_ids:
            raise ToolError("Provide at least one district id.")
        city = require_city(city_name)
        payload = await fetch_boundaries(
            ctx, district_ids, city, country_name, dissolve=dissolve
        )
        return ctx.finish(fit_boundaries(payload, ctx.backend.max_result_chars))
