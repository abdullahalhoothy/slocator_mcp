"""resolve_place: free text or coordinates -> ranked district matches.

Backend2's district search is a plain substring match, so users naming a
place in their own words ("the area around King Fahd Road and Tahlia") get
nothing useful. This tool fetches the city catalog and scores candidates
locally: exact name > prefix > substring > token overlap for text, and
point-in-polygon / nearest-centroid for coordinates. When the top two
candidates are close it flags the result ambiguous so the assistant asks the
user instead of guessing.
"""

from __future__ import annotations

import re
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext, require_city
from .districts import fetch_catalog, known_cities, public_district
from .geo import haversine_m, point_in_bbox, point_in_geometry

# Below this, a "match" is only a shared word like "Jeddah" in "Jeddah
# Corniche" and pointing at a random district is worse than returning nothing.
MIN_SCORE = 0.3

_STOPWORDS = {
    "the", "area", "around", "near", "in", "of", "and", "district",
    "neighbourhood", "neighborhood", "region", "zone", "city",
}


def _tokens(text: str) -> list[str]:
    return [
        t for t in re.findall(r"[\w\-']+", text.lower()) if t not in _STOPWORDS
    ]


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def score_text_match(query: str, district: dict[str, Any]) -> float:
    """0..1 confidence that *district* is what *query* refers to."""
    q = _normalise(query)
    if not q:
        return 0.0
    names = [
        _normalise(str(district.get("name_en") or "")),
        _normalise(str(district.get("name_ar") or "")),
    ]
    best = 0.0
    for name in names:
        if not name:
            continue
        if q == name:
            best = max(best, 1.0)
        elif name.startswith(q) or q.startswith(name):
            best = max(best, 0.85)
        elif q in name or name in q:
            best = max(best, 0.7)
    if best == 0.0:
        q_tokens = set(_tokens(query))
        if q_tokens:
            for name in names:
                n_tokens = set(_tokens(name))
                if n_tokens:
                    overlap = len(q_tokens & n_tokens) / len(q_tokens | n_tokens)
                    best = max(best, round(0.6 * overlap, 3))
    return best


def _confidence_label(score: float) -> str:
    if score >= 0.85:
        return "high"
    if score >= 0.6:
        return "medium"
    if score > 0:
        return "low"
    return "none"


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("Resolve Place"))
    async def resolve_place(
        query: str = "",
        lat: float | None = None,
        lon: float | None = None,
        city_name: str | None = None,
        country_name: str = DEFAULT_COUNTRY,
        max_candidates: int = 5,
    ) -> Any:
        """Resolve a place description to matching districts.

        Give either free text (``query`` — a district name, a street/landmark
        description, Arabic or English) or coordinates (``lat``/``lon``).
        Returns ranked candidates with a confidence level; when ``ambiguous``
        is true, ask the user which district they meant instead of picking
        one. ``city_name`` is required for text queries; for coordinates it
        narrows the search when known.
        """
        has_coords = lat is not None and lon is not None
        if not query.strip() and not has_coords:
            raise ToolError("Provide a query text or lat/lon coordinates.")

        cities = [city_name] if city_name else []
        if has_coords and not cities:
            # Search every city the platform actually covers, not a list
            # baked into this file.
            cities = await known_cities(ctx, country_name) or []
            if not cities:
                raise ToolError(
                    "Could not load the list of cities to search. Pass "
                    "city_name together with the coordinates."
                )

        scored: list[tuple[float, dict[str, Any], str]] = []
        for city in cities:
            require_city(city)
            catalog = await fetch_catalog(ctx, city, country_name)
            for district in catalog:
                if has_coords:
                    geom = district.get("geometry")
                    if point_in_geometry(lat, lon, geom):
                        scored.append((1.0, district, city))
                    elif point_in_bbox(lat, lon, district):
                        scored.append((0.8, district, city))
                    else:
                        dist_m = haversine_m(
                            lat, lon,
                            district.get("center_lat") or 0,
                            district.get("center_lon") or 0,
                        )
                        if dist_m <= 15_000:
                            scored.append((max(0.1, 0.6 - dist_m / 50_000), district, city))
                else:
                    score = score_text_match(query, district)
                    if score > 0:
                        scored.append((score, district, city))

        scored = [item for item in scored if item[0] >= MIN_SCORE]
        scored.sort(key=lambda item: item[0], reverse=True)
        top = scored[: max(1, min(max_candidates, 10))]

        candidates = []
        for score, district, city in top:
            entry = public_district(district)
            entry["city_name"] = city
            entry["confidence"] = _confidence_label(score)
            entry["score"] = round(score, 3)
            candidates.append(entry)

        ambiguous = (
            len(top) >= 2
            and top[0][0] - top[1][0] < 0.15
            and top[0][0] >= 0.6
        )
        # Street and landmark names are not in the district catalog, so a
        # sentence like "King Fahd Road and Tahlia" can only match on name
        # fragments. Say so instead of returning a confident-looking guess.
        weak = bool(top) and top[0][0] < 0.6

        if not candidates:
            note = (
                "No district matched that description. Ask the user for a "
                "district name or a lat/lon point."
            )
        elif ambiguous:
            note = "Several districts match — ask the user which one they mean."
        elif weak:
            note = (
                "Weak match: the description is not a district name. Confirm "
                "the district with the user, or resolve the street/landmark "
                "to lat/lon and call again with coordinates."
            )
        else:
            note = None

        return ctx.finish(
            {
                "query": query or None,
                "coordinates": {"lat": lat, "lon": lon} if has_coords else None,
                "ambiguous": ambiguous,
                "low_confidence": weak,
                "candidates": candidates,
                "note": note,
            }
        )
