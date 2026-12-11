"""get_area_details: the district profile, without its boundary.

The profile never includes the boundary polygon (that is
get_area_boundaries' job).
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import ensure_covered_city, fetch_district, public_district


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Get Area Details"))
    async def get_area_details(
        district_id: int,
        city_name: str,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Get a district's profile.

        Returns names, centre and bounding box (no boundary polygon); use
        get_area_boundaries when the outline itself is needed.
        """
        city = require_city(city_name)
        await ensure_covered_city(ctx, city, country_name)
        district = await fetch_district(ctx, district_id, city, country_name)
        return ctx.finish({"district": public_district(district)})
