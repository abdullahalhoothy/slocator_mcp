"""District catalog access shared by the search tools.

Backend2's district search is a substring match on English/Arabic names, so
callers that need the full boundary fetch the whole city catalog once and
work locally. Catalogs are cached per city for the process lifetime —
district boundaries change rarely.
"""

from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from .context import DEFAULT_COUNTRY, ToolContext, unwrap

_CATALOG_CACHE: dict[tuple[str, str], list[dict[str, Any]]] = {}
_CITY_CACHE: dict[str, list[str]] = {}


async def known_cities(
    ctx: ToolContext, country_name: str = DEFAULT_COUNTRY
) -> list[str] | None:
    """City names the platform covers, cached per country.

    Read from the platform rather than hardcoded, so a newly added city works
    without a change here. ``None`` means the lookup itself failed.
    """
    key = country_name.lower()
    if key in _CITY_CACHE:
        return _CITY_CACHE[key]
    try:
        payload = unwrap(
            await ctx.call_raw(
                "/fastapi/country_city", {}, message="Cities", method="GET"
            )
        )
    except ToolError:
        return None
    if not isinstance(payload, dict):
        return None
    for name, entries in payload.items():
        if str(name).lower() != key or not isinstance(entries, list):
            continue
        cities = [
            str(entry["name"])
            for entry in entries
            if isinstance(entry, dict) and entry.get("name")
        ]
        if cities:
            _CITY_CACHE[key] = cities
            return cities
    # The payload loaded fine, so this country simply has no cities here.
    # Returning None would report a working lookup as a failure.
    _CITY_CACHE[key] = []
    return []


async def ensure_covered_city(
    ctx: ToolContext, city_name: str, country_name: str = DEFAULT_COUNTRY
) -> None:
    """Reject a city the platform does not cover, before the backend answers.

    backend2 replies to an unknown city with a 500, which is indistinguishable
    from a real fault, so check the platform's own city list first. Best
    effort: if the list cannot be loaded, let the real call surface whatever
    it surfaces.
    """
    if not country_name.strip():
        raise ToolError(
            "country_name is required. Call list_cities to see what is covered."
        )
    known = await known_cities(ctx, country_name)
    if known is None:
        # The lookup itself failed; let the real call decide what happens.
        return
    if not known:
        raise ToolError(
            f"This platform has no data in '{country_name}'. Call list_cities "
            "to see the countries it covers."
        )
    if city_name.strip().lower() not in {name.lower() for name in known}:
        raise ToolError(
            f"'{city_name}' is not a city this platform covers. Covered: "
            + ", ".join(known)
            + "."
        )


async def fetch_catalog(
    ctx: ToolContext,
    city_name: str,
    country_name: str = DEFAULT_COUNTRY,
    *,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    """All districts of a city (geometry included), cached per city."""
    key = (country_name.lower(), city_name.lower())
    if use_cache and key in _CATALOG_CACHE:
        return _CATALOG_CACHE[key]

    try:
        payload = unwrap(
            await ctx.call_raw(
                "/fastapi/districts",
                {
                    "city_name": city_name,
                    "country_name": country_name,
                    "q": "",
                    "limit": 500,
                    "offset": 0,
                    "include_geometry": True,
                },
                message="District catalog",
            )
        )
    except ToolError as error:
        # An unknown city is a 404 inside the backend; point at the real
        # city list rather than repeating a hardcoded one.
        raise ToolError(
            f"No district data for '{city_name}'. Call list_cities to see "
            "the cities this platform covers."
        ) from error
    districts = payload.get("districts", []) if isinstance(payload, dict) else []
    if use_cache:
        _CATALOG_CACHE[key] = districts
    return districts


async def fetch_district(
    ctx: ToolContext,
    district_id: int,
    city_name: str,
    country_name: str = DEFAULT_COUNTRY,
) -> dict[str, Any]:
    """One district's profile (geometry included) from the cached catalog."""
    catalog = await fetch_catalog(ctx, city_name, country_name)
    for district in catalog:
        if district.get("district_id") == district_id:
            return district
    # Fall back to the detail endpoint (e.g. catalog was truncated at 500).
    payload = unwrap(
        await ctx.call_raw(
            "/fastapi/districts/detail",
            {
                "district_id": district_id,
                "city_name": city_name,
                "country_name": country_name,
            },
            message="District detail",
        )
    )
    return payload.get("district", payload) if isinstance(payload, dict) else {}


async def fetch_boundaries(
    ctx: ToolContext,
    district_ids: list[int],
    city_name: str,
    country_name: str = DEFAULT_COUNTRY,
    *,
    dissolve: bool = False,
) -> dict[str, Any]:
    """Raw borders payload (FeatureCollection) for the given districts."""
    payload = unwrap(
        await ctx.call_raw(
            "/fastapi/districts/borders",
            {
                "district_ids": district_ids,
                "dissolve": dissolve,
                "polygon": None,
                "city_name": city_name,
                "country_name": country_name,
            },
            message="District boundaries",
        )
    )
    return payload if isinstance(payload, dict) else {}


def public_district(district: dict[str, Any]) -> dict[str, Any]:
    """The model-facing district shape: identity + location, no geometry."""
    return {
        "district_id": district.get("district_id"),
        "name_en": district.get("name_en"),
        "name_ar": district.get("name_ar"),
        "center_lat": district.get("center_lat"),
        "center_lon": district.get("center_lon"),
        "bbox": {
            "min_lat": district.get("bbox_min_lat"),
            "min_lon": district.get("bbox_min_lon"),
            "max_lat": district.get("bbox_max_lat"),
            "max_lon": district.get("bbox_max_lon"),
        },
    }
