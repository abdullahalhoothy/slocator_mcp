"""get_area_details: district profile plus dataset coverage.

The profile never includes the boundary polygon (that is
get_area_boundaries' job). The coverage section probes each dataset with a
free sample call so "no data" is reported as a fact about the district, not
mistaken for a failure.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import fetch_district, public_district
from .intelligence import bbox_polygon, fetch_intelligence

_COVERAGE_CACHE: dict[tuple[str, str, int], dict[str, Any]] = {}
_LAYERS = ("population", "income", "real_estate")


async def probe_coverage(
    ctx: ToolContext,
    district: dict[str, Any],
    city_name: str,
    country_name: str,
) -> dict[str, Any]:
    """Which datasets have data for this district (sample probes, cached)."""
    key = (country_name.lower(), city_name.lower(), district.get("district_id"))
    if key in _COVERAGE_CACHE:
        return _COVERAGE_CACHE[key]

    polygons = bbox_polygon(district)

    async def _probe(layer: str) -> tuple[str, bool | None]:
        try:
            result = await fetch_intelligence(
                ctx, polygons, layer=layer, city_name=city_name,
                country_name=country_name, sample=True,
            )
            return layer, bool(result.get("has_data"))
        except ToolError:
            # None means "could not tell" — reporting False here would claim
            # the district has no data when the lookup merely failed.
            return layer, None

    results = await asyncio.gather(*(_probe(layer) for layer in _LAYERS))
    # Place coverage is deliberately absent: it can only be known by running
    # a search, and asserting True here would be an unverified claim.
    coverage = {layer: has for layer, has in results}
    if all(value is not None for value in coverage.values()):
        _COVERAGE_CACHE[key] = coverage
    return coverage


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Get Area Details"))
    async def get_area_details(
        district_id: int,
        city_name: str | None = None,
        country_name: str = DEFAULT_COUNTRY,
        include_coverage: bool = True,
    ) -> Any:
        """Get a district's profile and which datasets cover it.

        Returns names, centre and bounding box (no boundary polygon), plus a
        ``coverage`` section stating whether population, income and real
        estate data exist for the district — so an empty analysis result can
        be explained instead of looking like an error.
        """
        city = require_city(city_name)
        district = await fetch_district(ctx, district_id, city, country_name)
        profile = public_district(district)

        result: dict[str, Any] = {"district": profile}
        if include_coverage:
            result["coverage"] = await probe_coverage(
                ctx, district, city, country_name
            )
        return ctx.finish(result)
