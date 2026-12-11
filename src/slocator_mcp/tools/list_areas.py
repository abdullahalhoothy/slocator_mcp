"""list_areas: browse a city's districts.

City is required (no silent Riyadh default) and geometry is off by default —
boundaries are available from get_area_boundaries when actually needed.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city, unwrap
from .districts import public_district


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("List Areas"))
    async def list_areas(
        city_name: str | None = None,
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
        payload = unwrap(
            await ctx.call_raw(
                "/fastapi/districts",
                {
                    "city_name": city,
                    "country_name": country_name,
                    "q": query,
                    "limit": max(1, min(limit, 500)),
                    "offset": max(0, offset),
                    "include_geometry": include_geometry,
                },
                message="List districts",
            )
        )
        if not isinstance(payload, dict):
            payload = {}

        districts = payload.get("districts", []) or []
        if include_geometry:
            rows = districts
        else:
            rows = [public_district(d) for d in districts]

        return ctx.finish(
            {
                "city_name": payload.get("city_name", city),
                "total_count": payload.get("total_count", len(rows)),
                "districts": rows,
            }
        )
