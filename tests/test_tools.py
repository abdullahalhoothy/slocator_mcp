"""Unit tests for the pure logic inside the modular tools.

These cover the behaviours live testing exposed: category resolution against
the platform vocabulary (the ``coffee`` 500), place resolution scoring,
boundary simplification instead of coordinate stripping, competitor
aggregation, and error sanitisation.
"""

from __future__ import annotations

import json

import pytest
from fastmcp.exceptions import ToolError

from slocator_mcp.tools.area_boundaries import fit_boundaries
from slocator_mcp.tools.categories import (
    flatten_category_dict,
    validate_category,
)
from slocator_mcp.tools.compare_areas import _layer_view, derive_coverage
from slocator_mcp.tools.competitor_summary import aggregate_places
from slocator_mcp.tools.context import require_city, sanitize_message
from slocator_mcp.tools.geo import validate_polygons
from slocator_mcp.tools.intelligence import normalise_intelligence
from slocator_mcp.tools.places import search_places
from slocator_mcp.tools.resolve_place import MIN_SCORE, score_text_match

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


# --- resolve_place scoring --------------------------------------------------

def _district(name_en="Al Olaya", name_ar="العليا"):
    return {"name_en": name_en, "name_ar": name_ar}


def test_exact_name_scores_highest():
    assert score_text_match("Al Olaya", _district()) == 1.0


def test_prefix_and_substring_score_below_exact():
    assert score_text_match("Olaya", _district()) == 0.7
    assert score_text_match("Al Ol", _district()) == 0.85


def test_unrelated_name_scores_zero():
    assert score_text_match("Bathroom fixtures", _district()) == 0.0


def test_token_overlap_gives_partial_credit():
    score = score_text_match("Olaya district Riyadh", _district())
    assert 0 < score < 0.7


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


# --- competitor aggregation -------------------------------------------------

def test_aggregate_places_counts_and_weighted_rating():
    features = [
        {"properties": {"primaryType": "cafe", "rating": 4.0,
                        "user_ratings_total": 100, "priceLevel": "$$"}},
        {"properties": {"primaryType": "cafe", "rating": 5.0,
                        "user_ratings_total": 300, "priceLevel": "$"}},
        {"properties": {"primaryType": "bakery", "rating": 3.0,
                        "user_ratings_total": 0}},
    ]
    summary = aggregate_places(features)
    assert summary["total"] == 3
    assert summary["by_category"] == {"cafe": 2, "bakery": 1}
    # (4*100 + 5*300 + 3*1) / (100 + 300 + 1) = 4.75
    assert summary["average_rating"] == pytest.approx(4.75, abs=0.01)
    assert summary["price_level_mix"] == {"$$": 1, "$": 1}


def test_aggregate_places_handles_missing_fields():
    summary = aggregate_places([{"properties": {}}])
    assert summary["total"] == 1
    assert summary["average_rating"] is None


# --- intelligence normalisation ---------------------------------------------

def test_normalise_intelligence_strips_internal_fields_and_states_units():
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
    props = result["cells"][0]["properties"]
    assert "backend_opacity" not in props
    assert "Main_ID" not in props


def test_normalise_intelligence_empty_is_explicit_no_data():
    result = normalise_intelligence({"features": []}, "income", sample=True)
    assert result["has_data"] is False
    assert result["cells_returned"] == 0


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
            "cells": [{"properties": {}}],
        }
    )
    assert "cells" not in view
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


def test_weak_text_matches_are_dropped_not_reported():
    # "Jeddah Corniche" once resolved to a random district on the word "Jeddah".
    assert MIN_SCORE > 0.2


def test_failed_layer_is_unknown_not_no_data():
    view = _layer_view(
        {"has_data": False, "summary": {}, "error": "Rate limit exceeded."}
    )
    assert "Lookup failed" in view["note"]
    assert "No data" not in view["note"]
    assert derive_coverage(
        {"population": {"has_data": False, "error": "Rate limit exceeded."}}
    )["population"] is None
