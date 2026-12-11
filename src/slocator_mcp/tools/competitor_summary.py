"""competitor_summary: the answer to "who else is nearby?" in one call.

Aggregates the underlying places server-side — counts by category, weighted
average rating, price-level mix and density per 1,000 residents — so the
model never has to read a long raw list to answer a simple question. The
place list itself is included only when explicitly requested.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import fetch_district
from .intelligence import bbox_polygon, fetch_intelligence
from .places import search_places, slim_places


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def aggregate_places(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts, rating and price mix over raw place features."""
    by_category: Counter[str] = Counter()
    price_mix: Counter[str] = Counter()
    rating_sum = 0.0
    rating_weight = 0.0
    ratings_seen = 0

    for feature in features:
        props = feature.get("properties") or {}
        category = (
            props.get("primaryType")
            or props.get("primary_type")
            or (props.get("types") or [None])[0]
            or "unknown"
        )
        by_category[str(category)] += 1

        price = props.get("priceLevel", props.get("price_level"))
        if price is not None:
            price_mix[str(price)] += 1

        rating = _num(props.get("rating"))
        weight = _num(props.get("user_ratings_total")) or 0.0
        if rating is not None:
            ratings_seen += 1
            rating_sum += rating * (weight if weight > 0 else 1.0)
            rating_weight += weight if weight > 0 else 1.0

    return {
        "total": len(features),
        "by_category": dict(by_category.most_common()),
        "average_rating": (
            round(rating_sum / rating_weight, 2) if rating_weight > 0 else None
        ),
        "ratings_seen": ratings_seen,
        "price_level_mix": dict(price_mix.most_common()),
    }


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Competitor Summary"))
    async def competitor_summary(
        district_ids: list[int],
        category: str,
        city_name: str | None = None,
        include_places: bool = False,
        place_limit: int = 25,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Summarise competitors in one or more districts.

        Returns counts by category, average rating, price-level mix and
        places per 1,000 residents (when population data exists for the
        district; otherwise ``population`` explains the gap). Set
        ``include_places`` to also list the underlying places.
        """
        if not district_ids:
            raise ToolError("Provide at least one district id.")
        city = require_city(city_name)

        # search_places needs a polygon; district_ids makes it use the real
        # boundaries. A dummy circle is replaced before the backend call.
        from .geo import circle_polygon, feature_collection, polygon_feature

        placeholder = feature_collection([polygon_feature(circle_polygon(0, 0, 1))])
        result = await search_places(
            ctx,
            placeholder,
            boolean_query=category,
            city_name=city,
            country_name=country_name,
            district_ids=district_ids,
        )
        summary = aggregate_places(result.get("features", []))

        population_note = None
        per_1000 = None
        try:
            district = await fetch_district(ctx, district_ids[0], city, country_name)
            intel = await fetch_intelligence(
                ctx,
                bbox_polygon(district),
                layer="population",
                city_name=city,
                country_name=country_name,
                sample=True,
            )
            total_pop = (intel.get("summary") or {}).get("total")
            if total_pop:
                per_1000 = round(summary["total"] / total_pop * 1000, 3)
                population_note = (
                    "Density uses a sample population preview (a subset of "
                    "grid cells), so treat it as indicative."
                )
            else:
                population_note = (
                    "No population data for this district; density per "
                    "1,000 residents unavailable."
                )
        except ToolError:
            population_note = "Population lookup unavailable for this district."

        shaped: dict[str, Any] = {
            "district_ids": district_ids,
            "city_name": city,
            "query": result.get("query"),
            "complete": result.get("complete"),
            "progress": result.get("progress"),
            **summary,
            "places_per_1000_residents": per_1000,
            "population_note": population_note,
        }
        if include_places:
            shaped["places"] = slim_places(
                result, limit=max(1, min(place_limit, 100))
            )
        return ctx.finish(shaped)
