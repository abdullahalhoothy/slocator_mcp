"""Location intelligence tools.

These are the v1 surface: area discovery, boundaries, area intelligence and place
lookup. No tool writes platform data, but ``analyze_area`` is still flagged as
non-read-only because a paid run consumes the user's credits. Every tool is
independent so clients that filter tools (for example OpenAI's ``allowed_tools``)
still get a coherent subset.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token
from mcp.types import ToolAnnotations

from ..backend import BackendClient, BackendError
from ..log import get_logger
from ..shape import limit_payload

logger = get_logger(__name__)

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
# Paid analyses change account state (credits are consumed), so they are not
# read-only and must be confirmed by the user before running.
BILLABLE = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)


def _annotations(title: str, base: ToolAnnotations) -> ToolAnnotations:
    """Carry the title inside the annotations as well as on the tool.

    The directory policy names ``title`` as a tool annotation, while the MCP
    schema also allows a top-level ``Tool.title``; clients differ in which one
    they read, so both are populated.
    """
    return base.model_copy(update={"title": title})

DEFAULT_CITY = "Riyadh"
DEFAULT_COUNTRY = "Saudi Arabia"


def _current_access():
    token = get_access_token()
    if token is None or not token.subject:
        raise ToolError("This tool needs a signed-in S Locator account.")
    return token


def _current_uid() -> str:
    return _current_access().subject


def register_lookup_tools(mcp: FastMCP, backend: BackendClient) -> None:
    async def call(path: str, body: dict[str, Any], message: str) -> Any:
        try:
            payload = await backend.call(
                _current_access().token, path, body, message=message
            )
        except BackendError as error:
            raise ToolError(str(error)) from error
        return limit_payload(payload, backend.max_result_chars)

    def lookup_tool(title: str, *, billable: bool = False):
        return mcp.tool(
            title=title,
            annotations=_annotations(title, BILLABLE if billable else READ_ONLY),
        )

    @lookup_tool("List Areas")
    async def list_areas(
        query: str = "",
        limit: int = 50,
        offset: int = 0,
        include_geometry: bool = False,
        city_name: str = DEFAULT_CITY,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """List districts (neighbourhood-level areas) the platform knows about.

        Use this first when the user names a place in words ("Al Olaya",
        "north Riyadh") rather than coordinates. Returns district ids that the
        other tools accept. Set ``include_geometry`` only when boundaries are
        genuinely needed, because polygons are large.
        """
        return await call(
            "/fastapi/districts",
            {
                "city_name": city_name,
                "country_name": country_name,
                "q": query,
                "limit": max(1, min(limit, 500)),
                "offset": max(0, offset),
                "include_geometry": include_geometry,
            },
            "List districts",
        )

    @lookup_tool("Get Area Details")
    async def get_area_details(
        district_id: int,
        city_name: str = DEFAULT_CITY,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Get the profile of a single district: attributes, classification and
        descriptive detail. Use after ``list_areas`` to inspect one candidate.
        """
        return await call(
            "/fastapi/districts/detail",
            {
                "city_name": city_name,
                "country_name": country_name,
                "district_id": district_id,
            },
            "District detail",
        )

    @lookup_tool("Get Area Boundaries")
    async def get_area_boundaries(
        district_ids: list[int],
        dissolve: bool = False,
        city_name: str = DEFAULT_CITY,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Get the boundaries of one or more districts as GeoJSON.

        Set ``dissolve`` to merge the districts into a single outline, which is
        usually what you want before running an analysis over a combined area.
        """
        if not district_ids:
            raise ToolError("Provide at least one district id.")
        return await call(
            "/fastapi/districts/borders",
            {
                "city_name": city_name,
                "country_name": country_name,
                "district_ids": district_ids,
                "dissolve": dissolve,
                "polygon": None,
            },
            "District boundaries",
        )

    @lookup_tool("Analyze Area", billable=True)
    async def analyze_area(
        polygons: dict[str, Any],
        population: bool = True,
        income: bool = True,
        real_estate: bool = False,
        sample: bool = False,
        zoom_level: int = 12,
        city_name: str = DEFAULT_CITY,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Analyse a custom area and return intelligence for it.

        ``polygons`` must be a GeoJSON FeatureCollection of Polygon or
        MultiPolygon features; they are unioned before analysis. Enable only the
        dimensions the user asked about, because each one adds cost and time.

        Set ``sample`` for a preview that does not consume the user's credits.
        Leave it false when the user wants complete figures; analyses are then
        billed against their account exactly as in the web app.
        """
        if (
            not isinstance(polygons, dict)
            or polygons.get("type") != "FeatureCollection"
        ):
            raise ToolError("polygons must be a GeoJSON FeatureCollection.")
        return await call(
            "/fastapi/fetch_intelligence_by_polygon",
            {
                "user_id": _current_uid(),
                "polygons": polygons,
                "population": population,
                "income": income,
                "real_estate": real_estate,
                "sample": sample,
                "skip_purchase": False,
                "zoom_level": zoom_level,
                "city_name": city_name,
                "country_name": country_name,
            },
            "Area intelligence",
        )

    @lookup_tool("Find Places")
    async def find_places(
        polygons: dict[str, Any],
        boolean_query: str = "",
        excluded_names: list[str] | None = None,
        city_name: str = DEFAULT_CITY,
        country_name: str = DEFAULT_COUNTRY,
    ) -> Any:
        """Find points of interest inside an area.

        ``boolean_query`` is the platform's category filter (for example
        ``coffee OR cafe``). Pass ``excluded_names`` to drop brands the user does
        not care about. ``polygons`` must be a GeoJSON FeatureCollection.
        """
        if (
            not isinstance(polygons, dict)
            or polygons.get("type") != "FeatureCollection"
        ):
            raise ToolError("polygons must be a GeoJSON FeatureCollection.")
        return await call(
            "/fastapi/fetch_poi_by_polygon",
            {
                "user_id": _current_uid(),
                "polygons": polygons,
                "boolean_query": boolean_query,
                "excluded_names": excluded_names or [],
                "layer_id": "",
                "action": "full data",
                "city_name": city_name,
                "country_name": country_name,
            },
            "Place lookup",
        )
