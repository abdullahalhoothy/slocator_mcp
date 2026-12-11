"""analyze_demographics and analyze_real_estate.

Split by dataset family so a demographics question never drags real-estate
cost (or vice versa) along with it. Both default to the free sample; full
runs are billed exactly as in the web app. Every result states its units,
sample size and whether data exists — an empty result is reported as
"no data", never left for the model to guess at.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from .annotations import billable
from .context import DEFAULT_COUNTRY, ToolContext
from .geo import validate_polygons
from .intelligence import fetch_intelligence

_SAMPLE_NOTE = (
    "Sample preview: figures come from a sub-area of the requested polygon "
    "and are indicative, not exact totals for the whole area."
)


def _finish(ctx: ToolContext, result: dict[str, Any]) -> Any:
    """Attach a note that matches what the layers actually returned.

    ``has_data`` lives on each layer, not on the payload; reading it from the
    wrong level used to stamp "no data" on every response.
    """
    layers = result.get("layers")
    if isinstance(layers, dict) and layers:
        has_data = any(layer.get("has_data") for layer in layers.values())
    else:
        has_data = bool(result.get("has_data"))
    if not has_data:
        result["note"] = (
            "No data for the requested layers in this area. This is a data "
            "coverage gap, not an error."
        )
    elif result.get("sample"):
        result["note"] = _SAMPLE_NOTE
    return ctx.finish(result)


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**billable("Analyze Demographics"))
    async def analyze_demographics(
        polygons: dict[str, Any],
        city_name: str = "",
        population: bool = True,
        income: bool = True,
        sample: bool = True,
        zoom_level: int = 12,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Population and/or income intelligence for a custom area.

        ``polygons`` is a GeoJSON FeatureCollection (from
        get_area_boundaries). Defaults to the free ``sample`` preview; set
        ``sample=False`` for complete figures (billed to the user's account).
        Each layer states its units and sample size, and reports
        ``has_data=False`` explicitly when the area has no coverage.
        ``city_name`` is optional context; the polygon defines the area.
        """
        city = (city_name or "").strip()
        validate_polygons(polygons)
        layers = []
        if population:
            layers.append("population")
        if income:
            layers.append("income")
        if not layers:
            raise ToolError(
                "Enable at least one of population or income — asking for "
                "none would spend a lookup on data you did not request."
            )

        results = {}
        for layer in layers:
            results[layer] = await fetch_intelligence(
                ctx, polygons, layer=layer, city_name=city,
                country_name=country_name, sample=sample,
                zoom_level=zoom_level,
            )
        return _finish(ctx, {"layers": results, "sample": sample})

    @mcp.tool(**billable("Analyze Real Estate"))
    async def analyze_real_estate(
        polygons: dict[str, Any],
        city_name: str = "",
        sample: bool = True,
        zoom_level: int = 12,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Real-estate intelligence (shop rent per m²) for a custom area.

        ``polygons`` is a GeoJSON FeatureCollection. Defaults to the free
        ``sample`` preview; set ``sample=False`` for complete figures
        (billed). Units are stated in the result; ``has_data=False`` means
        the area has no real-estate coverage. ``city_name`` is optional
        context; the polygon defines the area.
        """
        city = (city_name or "").strip()
        validate_polygons(polygons)
        result = await fetch_intelligence(
            ctx, polygons, layer="real_estate", city_name=city,
            country_name=country_name, sample=sample, zoom_level=zoom_level,
        )
        return _finish(ctx, result)
