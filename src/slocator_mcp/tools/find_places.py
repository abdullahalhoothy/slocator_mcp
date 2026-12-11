"""find_places_in_districts and find_places_nearby.

Both tools share :mod:`.places` for the actual search. The district variant
searches inside real district boundaries (results are filtered to the chosen
districts and labelled with theirs); the nearby variant synthesises a circle
polygon around a point, which avoids district-boundary questions entirely.
Categories accept everyday words — synonyms are mapped to the platform's
canonical terms server-side, and every response states its total count and
whether the underlying dataset finished loading.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .geo import circle_polygon, feature_collection, polygon_feature
from .places import search_places, slim_places


def _shape_result(result: dict[str, Any], limit: int) -> dict[str, Any]:
    places = slim_places(result, limit=limit)
    return {
        "total_count": result.get("total_count"),
        "returned_count": len(places),
        "complete": result.get("complete"),
        "progress": result.get("progress"),
        "query": result.get("query"),
        "city_name": result.get("city_name"),
        "places": places,
        "note": (
            None
            if result.get("complete")
            else "Results are partial: the dataset is still loading. "
            "Counts may rise when re-asked shortly."
        ),
    }


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Find Places in Districts"))
    async def find_places_in_districts(
        district_ids: list[int],
        category: str,
        city_name: str | None = None,
        excluded_names: list[str] | None = None,
        limit: int = 100,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Find places of a category inside one or more districts.

        ``category`` is everyday language ("coffee", "grocery", "pharmacy") —
        synonyms map to the platform's canonical categories automatically.
        Results are filtered to the chosen districts and each place is
        labelled with its district. The response includes the total count
        and a ``complete`` flag; partial results are never presented as full.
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
        return ctx.finish(_shape_result(result, max(1, min(limit, 500))))

    @mcp.tool(**read_only("Find Places Nearby"))
    async def find_places_nearby(
        lat: float,
        lon: float,
        category: str,
        radius_m: float = 1000,
        city_name: str | None = None,
        excluded_names: list[str] | None = None,
        limit: int = 100,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Find places within a radius of a point ("what's within 1 km?").

        ``category`` accepts everyday words (synonyms are mapped). Results
        include the total count and a ``complete`` flag. ``city_name`` should
        be given when known; it is required by the backend search.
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
        shaped = _shape_result(result, max(1, min(limit, 500)))
        shaped["center"] = {"lat": lat, "lon": lon}
        shaped["radius_m"] = radius_m
        return ctx.finish(shaped)
