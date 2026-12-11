"""Geometry helpers shared by the place-resolution and search tools.

Pure functions over GeoJSON dicts — no backend calls — so they are unit
testable in isolation. Shapely does the heavy lifting (point-in-polygon,
simplification, circle synthesis).
"""

from __future__ import annotations

import math
from typing import Any

from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

EARTH_RADIUS_M = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two lat/lon points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def feature_collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def polygon_feature(geometry: dict[str, Any], properties: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": properties or {},
        "geometry": geometry,
    }


def circle_polygon(lat: float, lon: float, radius_m: float, segments: int = 48) -> dict[str, Any]:
    """GeoJSON Polygon approximating a circle of *radius_m* around a point."""
    dlat = radius_m / 111_320.0
    dlng = radius_m / (111_320.0 * max(math.cos(math.radians(lat)), 0.01))
    ring = []
    for i in range(segments + 1):
        theta = 2 * math.pi * i / segments
        ring.append([lon + dlng * math.cos(theta), lat + dlat * math.sin(theta)])
    return {"type": "Polygon", "coordinates": [ring]}


def point_in_geometry(lat: float, lon: float, geometry: dict[str, Any] | None) -> bool:
    if not geometry:
        return False
    try:
        return shape(geometry).contains(Point(lon, lat))
    except Exception:  # noqa: BLE001 - malformed geometry means "not inside"
        return False


def point_in_bbox(lat: float, lon: float, district: dict[str, Any]) -> bool:
    return (
        district.get("bbox_min_lat", 0) <= lat <= district.get("bbox_max_lat", 0)
        and district.get("bbox_min_lon", 0) <= lon <= district.get("bbox_max_lon", 0)
    )


def simplify_geometry(geometry: dict[str, Any], tolerance: float) -> dict[str, Any]:
    """Douglas-Peucker simplification; returns the input unchanged on failure."""
    try:
        geom = shape(geometry)
        if not geom.is_valid:
            from shapely.validation import make_valid

            geom = make_valid(geom)
        simplified = geom.simplify(tolerance, preserve_topology=True)
        if simplified.is_empty:
            return geometry
        return mapping(simplified)
    except Exception:  # noqa: BLE001 - fall back to the unsimplified geometry
        return geometry


def union_feature_collections(collections: list[dict[str, Any]]) -> dict[str, Any]:
    """Union every feature geometry across collections into one FeatureCollection."""
    geoms = []
    for collection in collections:
        for feature in collection.get("features", []):
            geom = feature.get("geometry")
            if geom:
                geoms.append(shape(geom))
    if not geoms:
        return feature_collection([])
    merged = unary_union(geoms)
    parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    return feature_collection(
        [polygon_feature(mapping(part)) for part in parts if not part.is_empty]
    )


def validate_polygons(polygons: Any) -> dict[str, Any]:
    """Validate a user-supplied FeatureCollection before it reaches backend2.

    Backend2 trusts the geometry blindly (an empty polygon surfaces as a raw
    database error), so reject empty/invalid input here with a clear message.
    """
    from fastmcp.exceptions import ToolError

    if not isinstance(polygons, dict) or polygons.get("type") != "FeatureCollection":
        raise ToolError("polygons must be a GeoJSON FeatureCollection.")
    features = polygons.get("features") or []
    if not features:
        raise ToolError("polygons must contain at least one feature.")
    for feature in features:
        geom = feature.get("geometry") if isinstance(feature, dict) else None
        if not geom or geom.get("type") not in {"Polygon", "MultiPolygon"}:
            raise ToolError(
                "Each feature must have Polygon or MultiPolygon geometry."
            )
        try:
            parsed = shape(geom)
        except Exception as exc:
            raise ToolError(f"Invalid polygon geometry: {exc}") from exc
        if parsed.is_empty or parsed.area == 0:
            raise ToolError("Polygons must have a non-zero area.")
    return polygons
