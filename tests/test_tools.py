"""Unit tests for the pure logic inside the modular tools.

These cover the behaviours live testing exposed: category validation against
the platform vocabulary (the ``coffee`` 500), boundary simplification instead
of coordinate stripping, competitor aggregation, and error sanitisation.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastmcp.exceptions import ToolError

from slocator_mcp.tools.aggregates import summarise_places
from slocator_mcp.tools.analyze_area import _finish
from slocator_mcp.tools.area_boundaries import fit_boundaries
from slocator_mcp.tools.categories import (
    flatten_category_dict,
    validate_category,
)
from slocator_mcp.tools.compare_areas import _layer_view, derive_coverage
from slocator_mcp.tools.context import require_city, sanitize_message
from slocator_mcp.tools.geo import validate_polygons
from slocator_mcp.tools.intelligence import normalise_intelligence
from slocator_mcp.tools.place_stats import _shape_result
from slocator_mcp.tools.places import search_places

# --- categories -------------------------------------------------------------

# A stand-in for the live category list backend2 serves.
VOCABULARY = {
    "cafe",
    "coffee_shop",
    "supermarket",
    "fast_food_restaurant",
    "gym",
}


def test_exact_category_is_accepted():
    assert validate_category("cafe", VOCABULARY) == "cafe"


def test_spacing_and_case_are_normalised_not_guessed():
    assert validate_category("Coffee Shop", VOCABULARY) == "coffee_shop"


def test_unknown_category_points_at_list_categories():
    # The server must not invent a mapping; the model looks the name up.
    with pytest.raises(ToolError) as raised:
        validate_category("coffee", VOCABULARY)
    message = str(raised.value)
    assert "list_categories" in message
    assert "coffee_shop" in message  # contains-hint so one retry often suffices


def test_boolean_terms_are_validated_individually():
    assert validate_category("cafe OR gym", VOCABULARY) == "cafe OR gym"


def test_keywords_are_not_treated_as_categories():
    assert validate_category("@blue bottle@", VOCABULARY) == "@blue bottle@"


def test_validation_is_skipped_when_the_vocabulary_is_unavailable():
    # A failed category lookup must not block every search.
    assert validate_category("anything at all", None) == "anything at all"


def test_flatten_category_dict():
    payload = {"food": ["cafe", "restaurant"], "nested": {"x": ["gym"]}}
    assert flatten_category_dict(payload) == {"cafe", "restaurant", "gym"}


# --- boundaries -------------------------------------------------------------

def _big_boundary(points=400):
    # A wiggly ring: simplification has real work to do, unlike a straight line.
    import math

    ring = [
        [float(i), round(10 * math.sin(i / 3.0), 6)] for i in range(points)
    ]
    ring.append(ring[0])
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"district_id": 1},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        ],
    }


def test_boundaries_are_simplified_not_stripped():
    payload = _big_boundary()
    fitted = fit_boundaries(payload, max_chars=7000)
    text = json.dumps(fitted)
    assert len(text) <= 7000
    geometry = fitted["features"][0]["geometry"]
    assert geometry is not None
    assert geometry["coordinates"], "coordinates must survive simplification"
    assert "_note" in fitted and "simplified" in fitted["_note"]


def test_small_boundaries_pass_through_unchanged():
    payload = _big_boundary(points=5)
    assert fit_boundaries(payload, max_chars=100_000) is payload


def test_boundaries_that_cannot_fit_fail_rather_than_lose_geometry():
    # Returning features with geometry=None looks like success but breaks
    # every tool downstream that consumes the outline.
    payload = _big_boundary()

    with pytest.raises(ToolError, match="too large to return"):
        fit_boundaries(payload, max_chars=50)


# --- intelligence normalisation ---------------------------------------------

def test_normalise_intelligence_summarises_without_returning_grid_cells():
    payload = {
        "features": [
            {
                "properties": {"Population_Count": 120, "backend_opacity": 0.5,
                               "Main_ID": 9},
                "geometry": {"type": "Polygon", "coordinates": []},
            }
        ],
        "metadata": {"zoom_level": 12},
        "records_count": 1,
    }
    result = normalise_intelligence(payload, "population", sample=True)
    assert result["has_data"] is True
    assert result["unit"] == "people per grid cell"
    assert result["summary"]["total"] == 120
    assert result["grid_cells"] == 1
    assert "cells" not in result


def test_normalise_intelligence_empty_is_explicit_no_data():
    result = normalise_intelligence({"features": []}, "income", sample=True)
    assert result["has_data"] is False
    assert result["grid_cells"] == 0


# --- validation & sanitisation ----------------------------------------------

def test_require_city_rejects_missing_city():
    with pytest.raises(ToolError):
        require_city(None)
    with pytest.raises(ToolError):
        require_city("  ")
    assert require_city(" Jeddah ") == "Jeddah"


def test_validate_polygons_rejects_empty_collection():
    with pytest.raises(ToolError):
        validate_polygons({"type": "FeatureCollection", "features": []})


def test_validate_polygons_rejects_zero_area():
    bad = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {},
             "geometry": {"type": "Polygon",
                          "coordinates": [[[0, 0], [0, 0], [0, 0], [0, 0]]]}},
        ],
    }
    with pytest.raises(ToolError):
        validate_polygons(bad)


def test_sanitize_message_strips_internal_paths_and_hosts():
    message = "404 for http://fetch-dataset:8002/fastapi/x at /app/data/file.json"
    cleaned = sanitize_message(message)
    assert "fetch-dataset" not in cleaned
    assert "/app/data" not in cleaned
    assert "[internal]" in cleaned


# --- layer labelling --------------------------------------------------------

def test_layer_view_labels_sample_totals_as_indicative():
    view = _layer_view(
        {
            "layer": "population",
            "has_data": True,
            "sample": True,
            "unit": "people per grid cell",
            "summary": {"cells_with_data": 2, "total": 51993.0},
        }
    )
    assert view["unit"] == "people per grid cell"
    assert "not a district total" in view["note"]


def test_layer_view_reports_missing_data():
    view = _layer_view({"has_data": False, "sample": True, "summary": {}})
    assert view["note"] == "No data for this layer in this district."


def test_coverage_is_derived_from_the_layers_already_fetched():
    # Probing each dataset again would triple the (30/hour) intelligence calls.
    assert derive_coverage(
        {
            "population": {"has_data": True},
            "income": {"has_data": False},
            "real_estate": {"has_data": True},
        }
    ) == {
        "population": True,
        "income": False,
        "real_estate": True,
    }


def test_unrequested_layers_are_unknown_not_missing_data():
    # A competition-only comparison must not claim the district has no data.
    coverage = derive_coverage({})
    assert coverage == {
        "population": None,
        "income": None,
        "real_estate": None,
    }


@pytest.mark.asyncio
async def test_empty_category_is_rejected_before_the_backend_is_called():
    # backend2 prices a search by category and rejects an empty list with a
    # database-shaped error, so the guard must fire first (ctx is never used).
    polygons = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [46.6, 24.6], [46.7, 24.6], [46.7, 24.7],
                        [46.6, 24.7], [46.6, 24.6],
                    ]],
                },
            }
        ],
    }
    with pytest.raises(ToolError, match="category is required"):
        await search_places(None, polygons, boolean_query="", city_name="Riyadh")


def test_a_search_with_no_matches_is_an_empty_result_not_an_error():
    # backend2 raises for an empty area; that is data, not a failure.
    polygons = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [46.6, 24.6], [46.7, 24.6], [46.7, 24.7],
                        [46.6, 24.7], [46.6, 24.6],
                    ]],
                },
            }
        ],
    }

    result = asyncio.run(
        search_places(
            _NoPlacesCtx(), polygons, boolean_query="cafe", city_name="Riyadh"
        )
    )

    assert result["total_count"] == 0
    assert result["features"] == []
    assert result["complete"] is True


def test_failed_layer_is_unknown_not_no_data():
    view = _layer_view(
        {"has_data": False, "summary": {}, "error": "Rate limit exceeded."}
    )
    assert "Lookup failed" in view["note"]
    assert "No data" not in view["note"]
    # Coverage is unknown, not "this area is empty".
    assert view["has_data"] is None
    # A failed lookup is neither True nor False, and not the same as "not asked".
    assert (
        derive_coverage(
            {"population": {"has_data": False, "error": "Rate limit exceeded."}}
        )["population"]
        == "failed"
    )


# --- analysis notes and result completeness ---------------------------------


class _StubCtx:
    def finish(self, payload):
        return payload


class _NoPlacesCtx:
    """Stands in for a backend that answers "no data found"."""

    user_id = "user-1"

    async def call_raw(self, path, body=None, *, message="", method="POST"):
        if path == "/fastapi/nearby_categories":
            # Vocabulary unavailable, so category validation is skipped.
            raise ToolError("unavailable")
        raise ToolError("No data found within the selected area for 'cafe'.")


def test_layers_with_data_are_not_reported_as_no_data():
    # ``has_data`` lives inside each layer. Reading it from the payload level
    # stamped "no data" on every demographics response with data in it.
    result = _finish(
        _StubCtx(),
        {"layers": {"population": {"has_data": True}}, "sample": True},
    )

    assert "No data" not in result["note"]
    assert "Sample preview" in result["note"]


def test_layers_without_data_are_reported_as_no_data():
    result = _finish(
        _StubCtx(),
        {"layers": {"population": {"has_data": False}}, "sample": True},
    )

    assert "No data" in result["note"]


def test_place_stats_return_aggregates_not_rows():
    shaped = _shape_result(
        {
            "features": [
                {"properties": {"name": "A", "rating": 4.0,
                                "user_ratings_total": 120,
                                "priceLevel": "2"}},
                {"properties": {"name": "B", "rating": 5.0,
                                "user_ratings_total": 30,
                                "priceLevel": "1"}},
                {"properties": {"name": "C"}},
            ],
            "total_count": 3,
            "complete": True,
            "progress": 100,
            "query": "cafe",
            "city_name": "Riyadh",
        }
    )

    assert "features" not in shaped
    assert "places" not in shaped
    assert shaped["total_count"] == 3
    assert shaped["complete"] is True
    assert shaped["places_counted"] == 3
    assert shaped["rating"]["mean"] == 4.5
    assert shaped["top_rated"][0]["name"] == "B"
    assert "note" not in shaped


def test_place_stats_say_so_when_the_dataset_is_still_loading():
    shaped = _shape_result(
        {
            "features": [{"properties": {"name": "A", "rating": 4.0}}],
            "total_count": 34,
            "complete": False,
            "progress": 40,
            "query": "cafe",
            "city_name": "Riyadh",
        }
    )

    assert shaped["complete"] is False
    assert "partial" in shaped["note"]


def test_summarise_places_excludes_unrated_places_from_the_mean():
    summary = summarise_places(
        [
            {"properties": {"name": "A", "rating": 4.0}},
            {"properties": {"name": "B", "rating": 5.0}},
            {"properties": {"name": "C"}},
        ]
    )

    assert summary["places_counted"] == 3
    assert summary["rating"]["rated"] == 2
    assert summary["rating"]["mean"] == 4.5
    assert summary["rating"]["distribution"]["4-4.5"] == 1
    assert summary["rating"]["distribution"]["4.5-5"] == 1


def test_summarise_places_reports_missing_values_explicitly():
    summary = summarise_places(
        [
            {"properties": {"name": "A", "priceLevel": "2"}},
            {"properties": {"name": "B"}},
            {"properties": {"name": "C", "priceLevel": ""}},
        ]
    )

    assert summary["rating"] is None
    assert summary["reviews"] is None
    assert summary["price_level"] == {"counts": {"2": 1}, "unknown": 2}


def test_top_rated_places_break_rating_ties_by_review_volume():
    summary = summarise_places(
        [
            {"properties": {"name": "Small", "rating": 5.0,
                            "user_ratings_total": 4}},
            {"properties": {"name": "Big", "rating": 5.0,
                            "user_ratings_total": 800}},
            {"properties": {"name": "Mid", "rating": 4.6,
                            "user_ratings_total": 50}},
            {"properties": {"name": "Unrated", "user_ratings_total": 5}},
            {"properties": {"name": "Fourth", "rating": 4.1}},
        ]
    )

    assert [place["name"] for place in summary["top_rated"]] == [
        "Big", "Small", "Mid"
    ]
