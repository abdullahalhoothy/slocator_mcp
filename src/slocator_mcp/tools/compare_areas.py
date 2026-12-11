"""compare_areas: several districts side by side in one call.

"Which of these three Jeddah districts is better for a supermarket?" used to
take a long chain of separate calls. This tool fans out per district and
returns one aligned table.

Cost drives the design: backend2 allows 30 intelligence lookups per hour per
account and returns one layer per request, so a comparison costs
``layers x districts`` lookups. The default fetches only the two layers that
answer a site-selection question (population and shop rent) across at most
three districts — six lookups, not the fifteen an all-layers/five-district
fan-out would cost. Competitor counts are free, and callers can pass
``layers=[]`` for a competition-only comparison. Sample mode only: nothing
is billed.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import fetch_district, public_district
from .geo import circle_polygon, feature_collection, polygon_feature
from .intelligence import bbox_polygon, fetch_intelligence
from .places import search_places

LAYERS = ("population", "income", "real_estate")
DEFAULT_LAYERS = ("population", "real_estate")
MAX_DISTRICTS = 3


def derive_coverage(
    layers: dict[str, dict[str, Any]],
) -> dict[str, bool | str | None]:
    """Coverage for the layers actually fetched.

    ``None`` = not asked for, ``True``/``False`` = asked and answered,
    ``"failed"`` = asked but the lookup errored, so coverage is unknown.
    A failed lookup must never read as "no data".
    """
    coverage: dict[str, bool | str | None] = {name: None for name in LAYERS}
    for name, layer in layers.items():
        coverage[name] = (
            "failed" if layer.get("error") else bool(layer.get("has_data"))
        )
    # No "places" entry: whether a district has places can only be answered
    # by running a search, and the competitor row already reports that.
    return coverage


def _layer_view(layer: dict[str, Any]) -> dict[str, Any]:
    """A layer summary with its unit and what it actually represents.

    Sample mode aggregates a random subset of grid cells, so a "total" is
    not the district's population. Saying that in the row stops a reader
    comparing 52k against 167k as if it meant anything.
    """
    view = {k: v for k, v in layer.items() if k != "cells"}
    error = view.pop("error", None)
    if error:
        # A failed lookup is not a coverage gap: "has_data: false" would read
        # as "this area is empty", so leave coverage unknown.
        view["has_data"] = None
        view["note"] = f"Lookup failed: {error}"
    elif not view.get("has_data"):
        view["note"] = "No data for this layer in this district."
    elif view.get("sample"):
        view["note"] = "Sample grid cells — indicative, not a district total."
    return view


async def _one_district(
    ctx: ToolContext,
    district_id: int,
    city: str,
    country_name: str,
    category: str,
    layers: list[str],
) -> dict[str, Any]:
    district = await fetch_district(ctx, district_id, city, country_name)
    polygons = bbox_polygon(district)

    async def _layer(name: str) -> tuple[str, dict[str, Any]]:
        try:
            result = await fetch_intelligence(
                ctx, polygons, layer=name, city_name=city,
                country_name=country_name, sample=True,
            )
        except ToolError as error:
            result = {"has_data": False, "summary": {}, "error": str(error)}
        return name, result

    fetched = dict(await asyncio.gather(*(_layer(name) for name in layers)))

    competitors: dict[str, Any] = {"total_count": None}
    if not category:
        competitors["note"] = "No category given, so competitors were not compared."
    else:
        try:
            placeholder = feature_collection([polygon_feature(circle_polygon(0, 0, 1))])
            found = await search_places(
                ctx, placeholder, boolean_query=category, city_name=city,
                country_name=country_name, district_ids=[district_id],
            )
            # The backend's own count; no derived rating or price statistics.
            competitors = {
                "total_count": found.get("total_count"),
                "complete": found.get("complete"),
            }
        except ToolError as error:
            competitors["note"] = f"Competitor lookup failed: {error}"

    return {
        "district": public_district(district),
        "coverage": derive_coverage(fetched),
        "layers": {name: _layer_view(layer) for name, layer in fetched.items()},
        "competitors": competitors,
    }


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Compare Areas"))
    async def compare_areas(
        district_ids: list[int],
        city_name: str,
        category: str = "",
        layers: list[str] | None = None,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Compare up to three districts on competitors and sample demographics.

        Each intelligence layer costs one backend lookup per district, and
        the account allows 30 per hour, so only the layers you request are
        fetched. The default (``population`` and ``real_estate``) covers the
        usual "which district suits this business?" question. Add ``income``
        only when it matters — it is missing for many districts. Pass
        ``layers=[]`` for a competition-only comparison at no lookup cost.

        Competitor counts are always free. Samples only: nothing is billed.
        """
        if not district_ids:
            raise ToolError("Provide at least one district id.")
        # Repeats would fetch and bill the same district twice.
        district_ids = list(dict.fromkeys(district_ids))
        if len(district_ids) > MAX_DISTRICTS:
            raise ToolError(
                f"Compare at most {MAX_DISTRICTS} districts at once; split "
                "larger sets into separate calls."
            )
        city = require_city(city_name)
        requested = list(DEFAULT_LAYERS) if layers is None else list(layers)
        unknown = [name for name in requested if name not in LAYERS]
        if unknown:
            raise ToolError(
                f"Unknown layer(s) {unknown}. Choose from {', '.join(LAYERS)}."
            )
        requested = list(dict.fromkeys(requested))  # drop repeats, keep order

        rows = await asyncio.gather(
            *(
                _one_district(ctx, did, city, country_name, category, requested)
                for did in district_ids
            )
        )
        # Succeeding while every lookup failed reports an outage as a result.
        attempted = [
            value for row in rows for value in row["coverage"].values()
            if value is not None
        ]
        if attempted and all(value == "failed" for value in attempted):
            raise ToolError(
                "Every intelligence lookup failed, so there is nothing to "
                "compare. This is not a data gap — retry shortly, or pass "
                "layers=[] for a competition-only comparison."
            )

        return ctx.finish(
            {
                "city_name": city,
                "category": category,
                "sample": True,
                "layers": requested,
                "intelligence_lookups": len(requested) * len(district_ids),
                # Without this, null reads as "no data" rather than "not asked".
                "coverage_legend": (
                    "true = data exists, false = requested but empty, "
                    "'failed' = lookup errored, null = layer not requested"
                ),
                "districts": list(rows),
            }
        )
