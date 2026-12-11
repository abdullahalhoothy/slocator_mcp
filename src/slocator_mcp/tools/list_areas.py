"""list_areas: browse a city's districts.

City is required (no silent Riyadh default) and geometry is off by default —
boundaries are available from get_area_boundaries when actually needed.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city, unwrap
from .districts import public_district


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("List Areas"))
    async def list_areas(
        city_name: str,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
        include_geometry: bool = False,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """List districts in a city, optionally filtered by name.

        ``city_name`` is required. Returns district ids (with English/Arabic
        names and centres) that the other tools accept. Geometry is excluded
        unless ``include_geometry`` is set — use get_area_boundaries for
        outlines instead.
        """
        city = require_city(city_name)
        effective_limit = max(1, min(limit, 500))
        try:
            payload = unwrap(
                await ctx.call_raw(
                    "/fastapi/districts",
                    {
                        "city_name": city,
                        "country_name": country_name,
                        "q": query,
                        "limit": effective_limit,
                        "offset": max(0, offset),
                        "include_geometry": include_geometry,
                    },
                    message="List districts",
                )
            )
        except ToolError as error:
            # An unknown city is the common cause; point at the real list
            # instead of leaving a bare "no data" for the caller to decode.
            raise ToolError(
                f"{error} Check that '{city}' is covered: call list_cities."
            ) from error
        if not isinstance(payload, dict):
            payload = {}

        districts = payload.get("districts", []) or []
        if include_geometry:
            rows = districts
        else:
            rows = [public_district(d) for d in districts]

        total = payload.get("total_count", len(rows))
        truncated = isinstance(total, int) and len(rows) < total
        return ctx.finish(
            {
                "city_name": payload.get("city_name", city),
                "total_count": total,
                "returned_count": len(rows),
                "districts": rows,
                "note": (
                    f"Showing {len(rows)} of {total} districts "
                    f"(limit={effective_limit}). Raise limit or use offset "
                    "to see more."
                    if truncated
                    else None
                ),
            }
        )
