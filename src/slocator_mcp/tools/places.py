"""Place search shared by find-places, nearby and competitor tools.

One internal entry point (:func:`search_places`) so every place-facing tool
gets the same guarantees: canonical category terms, validated polygons,
district filtering/labelling and an explicit completeness flag. Tools differ
only in how they build the search polygon and shape the result.
"""

from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from .categories import known_categories, validate_category
from .context import DEFAULT_COUNTRY, ToolContext, unwrap
from .districts import fetch_boundaries
from .geo import point_in_geometry, validate_polygons


def _feature_point(feature: dict[str, Any]) -> tuple[float, float] | None:
    geom = feature.get("geometry") or {}
    coords = geom.get("coordinates")
    if geom.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return float(coords[1]), float(coords[0])  # lat, lon
    return None


def _slim_feature(feature: dict[str, Any]) -> dict[str, Any]:
    props = feature.get("properties") or {}
    slim: dict[str, Any] = {
        "name": props.get("name"),
        "category": props.get("primaryType") or props.get("primary_type"),
    }
    for key in ("rating", "user_ratings_total", "priceLevel", "price_level"):
        if props.get(key) is not None:
            slim[key] = props[key]
    point = _feature_point(feature)
    if point:
        slim["lat"], slim["lon"] = point
    if feature.get("district_id") is not None:
        slim["district_id"] = feature["district_id"]
    if feature.get("district_name") is not None:
        slim["district_name"] = feature["district_name"]
    return slim


async def search_places(
    ctx: ToolContext,
    polygons: dict[str, Any],
    *,
    boolean_query: str = "",
    excluded_names: list[str] | None = None,
    city_name: str,
    country_name: str = DEFAULT_COUNTRY,
    district_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Run a place search and return a normalised, labelled result.

    When *district_ids* are given, the search polygon is replaced by the
    districts' real boundaries (so results cannot leak into neighbouring
    districts) and every result is tagged with its district.
    """
    validate_polygons(polygons)
    # backend2 prices a search by its categories and rejects an empty list
    # with a database-shaped error, so refuse it before any network call.
    if not boolean_query or not boolean_query.strip():
        raise ToolError(
            "A category is required, for example 'supermarket' or 'coffee'."
        )
    # The platform's own vocabulary is the source of truth. Anything else is
    # refused with a pointer to list_categories rather than guessed at.
    query = validate_category(boolean_query, await known_categories(ctx))

    district_geometries: dict[int, dict[str, Any]] = {}
    search_polygons = polygons
    if district_ids:
        borders = await fetch_boundaries(
            ctx, district_ids, city_name, country_name, dissolve=False
        )
        features = borders.get("features", [])
        for feature in features:
            did = (feature.get("properties") or {}).get("district_id")
            if did is not None and feature.get("geometry"):
                district_geometries[did] = feature["geometry"]
        if district_geometries:
            search_polygons = {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": {}, "geometry": g}
                    for g in district_geometries.values()
                ],
            }

    try:
        payload = unwrap(
            await ctx.call_raw(
                "/fastapi/fetch_poi_by_polygon",
                {
                    "user_id": ctx.user_id,
                    "polygons": search_polygons,
                    "boolean_query": query,
                    "excluded_names": excluded_names or [],
                    "layer_id": "",
                    "action": "full data",
                    "city_name": city_name,
                    "country_name": country_name,
                },
                message="Place lookup",
            )
        )
    except ToolError as error:
        # The backend raises when an area holds no matches. Nothing found is
        # an empty result, not a failure, so report it as data instead.
        if "no data found" not in str(error).lower():
            raise
        return {
            "features": [],
            "total_count": 0,
            "returned_count": 0,
            "complete": True,
            "progress": 100,
            "query": query,
            "city_name": city_name,
            "note": "No places of this category were found in the area searched.",
        }
    if not isinstance(payload, dict):
        payload = {}

    features = payload.get("features", []) or []
    labelled: list[dict[str, Any]] = []
    for feature in features:
        item = dict(feature)
        point = _feature_point(feature)
        if point and district_geometries:
            lat, lon = point
            for did, geom in district_geometries.items():
                if point_in_geometry(lat, lon, geom):
                    item["district_id"] = did
                    break
        labelled.append(item)

    complete = payload.get("progress_complete") is not False
    return {
        "features": labelled,
        "total_count": payload.get("records_count", len(labelled)),
        "returned_count": len(labelled),
        "complete": complete,
        "progress": payload.get("progress"),
        "query": query,
        "city_name": city_name,
    }


def slim_places(result: dict[str, Any], limit: int | None = None) -> list[dict[str, Any]]:
    """Model-facing place rows (no raw geometry, no internal fields)."""
    features = result.get("features", [])
    if limit is not None:
        features = features[:limit]
    return [_slim_feature(f) for f in features]
