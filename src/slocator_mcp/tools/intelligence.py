"""Area-intelligence access shared by analyze, coverage and compare tools.

Backend2 returns raw grid cells with internal field names and no units. This
module normalises them: friendly field names, stated units, sample size, and
an explicit ``has_data`` flag so an empty result reads as "no data" rather
than a failure.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from .context import DEFAULT_COUNTRY, ToolContext, unwrap
from .geo import validate_polygons

# backend2 rate-limits this route to 30 calls per hour per account, so a
# single comparison can exhaust a user's budget. Repeat queries for the same
# polygon/layer inside one session are served from here.
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 900.0
_CACHE_MAX_ENTRIES = 256

# layer -> (backend field, friendly name, unit)
LAYER_FIELDS: dict[str, tuple[str, str, str]] = {
    "population": ("Population_Count", "population", "people per grid cell"),
    # backend2 never states income's unit, so say so rather than guess at SAR.
    "income": ("income", "income", "unit not documented by the platform"),
    "real_estate": ("shop_avg_rent_price_per_m2", "avg_shop_rent", "SAR per m² per month"),
}

_INTERNAL_KEYS = {"backend_opacity", "records_count", "main_id", "grid_id", "level"}


def _summarise(features: list[dict[str, Any]], field: str) -> dict[str, Any]:
    values = []
    for feature in features:
        props = feature.get("properties") or {}
        value = props.get(field)
        if isinstance(value, (int, float)):
            values.append(float(value))
    if not values:
        return {"cells_with_data": 0}
    return {
        "cells_with_data": len(values),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "mean": round(sum(values) / len(values), 2),
        "total": round(sum(values), 2),
    }


def normalise_intelligence(
    payload: Any, layer: str, *, sample: bool
) -> dict[str, Any]:
    """Reshape a backend2 intelligence payload into a model-facing summary."""
    field, friendly, unit = LAYER_FIELDS[layer]
    data = payload if isinstance(payload, dict) else {}
    features = data.get("features", []) or []
    metadata = data.get("metadata") or {}

    cells = []
    for feature in features:
        props = {
            k: v
            for k, v in (feature.get("properties") or {}).items()
            if k.lower() not in _INTERNAL_KEYS
        }
        cells.append({"properties": props, "geometry": feature.get("geometry")})

    summary = _summarise(features, field)
    return {
        "layer": layer,
        "has_data": bool(features),
        "sample": sample,
        "unit": unit,
        "field": friendly,
        "summary": summary,
        "cells_returned": len(cells),
        "zoom_level": metadata.get("zoom_level"),
        "cells": cells,
    }


def _cache_key(
    polygons: dict[str, Any],
    layer: str,
    city_name: str,
    country_name: str,
    sample: bool,
    zoom_level: int,
) -> str:
    raw = json.dumps(
        {
            "polygons": polygons,
            "layer": layer,
            "city": city_name.lower(),
            "country": country_name.lower(),
            "sample": sample,
            "zoom": zoom_level,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def fetch_intelligence(
    ctx: ToolContext,
    polygons: dict[str, Any],
    *,
    layer: str,
    city_name: str,
    country_name: str = DEFAULT_COUNTRY,
    sample: bool = True,
    zoom_level: int = 12,
) -> dict[str, Any]:
    """One intelligence layer for a polygon, normalised for the model."""
    validate_polygons(polygons)

    key = _cache_key(polygons, layer, city_name, country_name, sample, zoom_level)
    cached = _CACHE.get(key)
    if cached is not None and cached[0] > time.time():
        return cached[1]

    payload = unwrap(
        await ctx.call_raw(
            "/fastapi/fetch_intelligence_by_polygon",
            {
                "user_id": ctx.user_id,
                "polygons": polygons,
                "population": layer == "population",
                "income": layer == "income",
                "real_estate": layer == "real_estate",
                "sample": sample,
                "skip_purchase": False,
                "zoom_level": zoom_level,
                "city_name": city_name,
                "country_name": country_name,
            },
            message="Area intelligence",
        )
    )
    result = normalise_intelligence(payload, layer, sample=sample)
    if len(_CACHE) >= _CACHE_MAX_ENTRIES:
        _CACHE.clear()
    _CACHE[key] = (time.time() + _CACHE_TTL_SECONDS, result)
    return result


def bbox_polygon(district: dict[str, Any]) -> dict[str, Any]:
    """FeatureCollection from a district's bounding box (coverage probes)."""
    min_lon, min_lat = district.get("bbox_min_lon"), district.get("bbox_min_lat")
    max_lon, max_lat = district.get("bbox_max_lon"), district.get("bbox_max_lat")
    ring = [
        [min_lon, min_lat],
        [max_lon, min_lat],
        [max_lon, max_lat],
        [min_lon, max_lat],
        [min_lon, min_lat],
    ]
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        ],
    }
