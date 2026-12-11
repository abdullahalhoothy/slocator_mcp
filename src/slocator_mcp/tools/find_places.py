"""find_places_in_districts and find_places_nearby.

Both tools share :mod:`.places` for the actual search. The district variant
searches inside real district boundaries (results are filtered to the chosen
districts and labelled with theirs); the nearby variant synthesises a circle
polygon around a point, which avoids district-boundary questions entirely.
Categories must be exact names from the platform's own vocabulary; call
list_categories to look one up. Every response states its total count and
whether the underlying dataset finished loading.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .geo import circle_polygon, feature_collection, polygon_feature
from .places import search_places, slim_places


def _shape_result(result: dict[str, Any], limit: int) -> dict[str, Any]:
    """Model-facing place list whose ``complete`` flag means what it says.

    ``complete`` is true only when the dataset finished loading *and* every
    match is in this response. Capping to ``limit`` makes the list partial
    even when the dataset itself is complete.
    """
    places = slim_places(result, limit=limit)
    total = result.get("total_count")
    dataset_complete = bool(result.get("complete"))
    truncated = isinstance(total, int) and len(places) < total

    if not dataset_complete:
        note = (
            "Results are partial: the dataset is still loading. "
            "Counts may rise when re-asked shortly."
        )
    elif truncated:
        note = (
            f"Showing {len(places)} of {total} matches (limit={limit}). "
            "Raise limit to see more."
        )
    else:
        note = None

    return {
        "total_count": total,
        "returned_count": len(places),
        "complete": dataset_complete and not truncated,
        "dataset_complete": dataset_complete,
        "progress": result.get("progress"),
        "query": result.get("query"),
        "city_name": result.get("city_name"),
        "places": places,
        "note": note,
    }


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Find Places in Districts"))
    async def find_places_in_districts(
        district_ids: list[int],
        category: str,
        city_name: str,
        excluded_names: list[str] | None = None,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Find places of a category inside one or more districts.

        ``category`` must be one of the platform's category names; call
        list_categories when unsure. Results are filtered to the chosen
        districts and each place is labelled with its district. The response
        includes the total count and a ``complete`` flag; partial results are
        never presented as full.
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
        return ctx.finish(_shape_result(result, limit))

    @mcp.tool(**read_only("Find Places Nearby"))
    async def find_places_nearby(
        lat: float,
        lon: float,
        category: str,
        city_name: str,
        radius_m: float = 1000,
        excluded_names: list[str] | None = None,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Find places within a radius of a point ("what's within 1 km?").

        ``category`` must be one of the platform's category names; call
        list_categories when unsure. Results include the total count and a
        ``complete`` flag. ``city_name`` scopes the search.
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
        shaped = _shape_result(result, limit)
        shaped["center"] = {"lat": lat, "lon": lon}
        shaped["radius_m"] = radius_m
        return ctx.finish(shaped)
