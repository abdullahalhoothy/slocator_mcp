"""Result shaping for MCP client size limits."""

from __future__ import annotations

import json

from slocator_mcp.shape import limit_payload, reconcile_completeness


def _feature_collection(points: int) -> dict:
    return {
        "data": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": "Area"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[i, i] for i in range(points)]],
                    },
                }
            ],
        }
    }


def test_small_payload_passes_through_unchanged() -> None:
    payload = {"data": {"population": 42}}

    assert limit_payload(payload, 1000) is payload


def test_geometry_is_dropped_before_truncating() -> None:
    payload = _feature_collection(points=200)

    result = limit_payload(payload, 2000)
    text = json.dumps(result)

    assert "<geometry omitted>" in text
    assert len(text) <= 2000
    assert "Area" in text


def test_oversized_non_geometry_payload_is_truncated_to_valid_json() -> None:
    payload = {"data": [{"value": "x" * 50} for _ in range(500)]}

    result = limit_payload(payload, 2000)

    assert result["truncated"] is True
    assert result["_note"]
    # A truncated JSON string cannot be parsed, so it must never be returned.
    assert "preview" not in result
    assert len(result["data"]) < 500
    assert len(json.dumps(result)) <= 2000


def test_a_capped_list_does_not_keep_stale_counters() -> None:
    # A reply claiming "196 returned, complete" beside 10 rows is worse than
    # one that is visibly shortened.
    payload = {
        "total_count": 196,
        "returned_count": 196,
        "complete": True,
        "places": [{"name": f"p{i}", "value": "x" * 100} for i in range(196)],
    }

    result = limit_payload(payload, 4000)

    assert result["truncated"] is True
    assert result["returned_count"] == len(result["places"])
    assert result["complete"] is False


def test_truncation_keeps_the_payload_shape() -> None:
    payload = {
        "total_count": 300,
        "returned_count": 300,
        "complete": True,
        "places": [{"name": f"p{i}", "v": "x" * 20} for i in range(300)],
    }

    result = limit_payload(payload, 3000)

    assert result["truncated"] is True
    # No wrapper: clients keep seeing the keys they always get.
    assert "data" not in result
    assert "places" in result and "total_count" in result


def test_truncation_keeps_the_largest_slice_that_fits() -> None:
    payload = {"places": [{"name": f"p{i}", "v": "x" * 20} for i in range(200)]}

    result = limit_payload(payload, 4000)

    # A fixed ladder used to jump from 200 straight down to 50 here.
    assert len(result["places"]) > 50


def test_reconcile_overrides_a_wrong_complete_flag() -> None:
    # Whatever a tool claims, the funnel has the last word.
    shaped = reconcile_completeness(
        {
            "total_count": 196,
            "returned_count": 196,
            "complete": True,
            "places": [{"name": "only one"}],
        }
    )

    assert shaped["returned_count"] == 1
    assert shaped["complete"] is False


def test_reconcile_respects_an_incomplete_upstream_dataset() -> None:
    shaped = reconcile_completeness(
        {
            "total_count": 1,
            "dataset_complete": False,
            "complete": True,
            "places": [{"name": "only one"}],
        }
    )

    assert shaped["complete"] is False
