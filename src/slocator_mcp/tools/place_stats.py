"""place_stats_in_districts and place_stats_nearby: aggregate place answers.

Both tools answer count-and-quality questions about a category in an area:
how many places match, how they are rated, how reviewed they are, their
price-level mix, and the three highest-rated names. The matched records
themselves never leave the server — see :mod:`.aggregates`.

The district variant searches inside real district boundaries; the nearby
variant synthesises a circle around a point. Categories must be exact names
from the platform's own vocabulary; call list_categories to look one up.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .aggregates import summarise_places
from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .geo import circle_polygon, feature_collection, polygon_feature
from .places import search_places


def _shape_result(result: dict[str, Any]) -> dict[str, Any]:
    """Model-facing aggregate reply.

    ``complete`` is false while the backend is still loading the dataset;
    the figures then cover only the part loaded so far.
    """
    complete = bool(result.get("complete"))
    shaped: dict[str, Any] = {
        "query": result.get("query"),
        "city_name": result.get("city_name"),
        "total_count": result.get("total_count"),
        "complete": complete,
        "progress": result.get("progress"),
    }
    shaped.update(summarise_places(result.get("features") or []))
    if not complete:
        shaped["note"] = (
            "Results are partial: the dataset is still loading. Figures cover "
            "only the part loaded so far; ask again shortly."
        )
    return shaped


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Place Stats in Districts"))
    async def place_stats_in_districts(
        district_ids: list[int],
        category: str,
        city_name: str,
        excluded_names: list[str] | None = None,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Summarise places of a category inside one or more districts.

        ``category`` must be one of the platform's category names; call
        list_categories when unsure. Returns aggregates only — the total
        count, rating statistics, review volume, price-level counts and the
        three highest-rated names — never the full list of places.
        ``excluded_names`` drops places whose name contains any of those
        strings. ``complete`` is false while the dataset is still loading.
        """
        if not district_ids:
            raise ToolError("Provide at least one district id.")
        city = require_city(city_name)
        # Placeholder polygon; search_places replaces it with the real
        # district boundaries when district_ids are given.
        placeholder = feature_collection([polygon_feature(circle_polygon(0, 0, 1))])
        result = await search_places(
            ctx,
            placeholder,
            boolean_query=category,
            excluded_names=excluded_names,
            city_name=city,
            country_name=country_name,
            district_ids=district_ids,
        )
        return ctx.finish(_shape_result(result))

    @mcp.tool(**read_only("Place Stats Nearby"))
    async def place_stats_nearby(
        lat: float,
        lon: float,
        category: str,
        city_name: str,
        radius_m: float = 1000,
        excluded_names: list[str] | None = None,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Summarise places of a category within a radius of a point.

        ``category`` must be one of the platform's category names; call
        list_categories when unsure. Returns the same aggregates as
        place_stats_in_districts — the total count, rating statistics,
        review volume, price-level counts and the three highest-rated names —
        never the full list of places. ``city_name`` scopes the search.
        """
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ToolError("lat/lon out of range.")
        if radius_m <= 0:
            raise ToolError("radius_m must be positive.")
        city = require_city(city_name)
        polygons = feature_collection(
            [polygon_feature(circle_polygon(lat, lon, min(radius_m, 50_000)))]
        )
        result = await search_places(
            ctx,
            polygons,
            boolean_query=category,
            excluded_names=excluded_names,
            city_name=city,
            country_name=country_name,
        )
        shaped = _shape_result(result)
        shaped["center"] = {"lat": lat, "lon": lon}
        shaped["radius_m"] = radius_m
        return ctx.finish(shaped)
