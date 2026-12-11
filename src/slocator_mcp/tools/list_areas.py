"""list_areas: browse a city's districts.

City is required (no silent Riyadh default) and geometry is off by default —
boundaries are available from get_area_boundaries when actually needed.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city, unwrap
from .districts import ensure_covered_city, public_district


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("List Areas"))
    async def list_areas(
        city_name: str,
        query: str = "",
        limit: Annotated[int, Field(ge=1, le=500)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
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
        await ensure_covered_city(ctx, city, country_name)
        try:
            payload = unwrap(
                await ctx.call_raw(
                    "/fastapi/districts",
                    {
                        "city_name": city,
                        "country_name": country_name,
                        "q": query,
                        "limit": limit,
                        "offset": offset,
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
        rows = []
        for district in districts:
            row = public_district(district)
            if include_geometry:
                # The record keeps its shape; geometry is an added field rather
                # than a different schema.
                row["geometry"] = district.get("geometry")
            rows.append(row)

        total = payload.get("total_count", len(rows))
        truncated = isinstance(total, int) and len(rows) < total
        if truncated and not rows:
            note = f"No districts at offset {offset}; this city has {total}."
        elif truncated:
            note = (
                f"Showing {len(rows)} of {total} districts (limit={limit}). "
                "Raise limit or use offset to see more."
            )
        else:
            note = None
        return ctx.finish(
            {
                "city_name": payload.get("city_name", city),
                "total_count": total,
                "returned_count": len(rows),
                "districts": rows,
                "note": note,
            }
        )
