"""Result shaping for MCP client size limits."""

from __future__ import annotations

import json

from slocator_mcp.shape import limit_payload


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
    assert len(result["data"]["data"]) < 500
    assert len(json.dumps(result)) <= 2000
