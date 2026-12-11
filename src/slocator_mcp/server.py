"""FastMCP server definition.

The instructions below are the cross-provider equivalent of a skill: every MCP
client reads them, so the model learns the intended workflow instead of inferring
it from tool names alone.
"""

from __future__ import annotations

from importlib.metadata import version

from fastmcp import FastMCP

from .config_factory import McpConfig

# Reported in serverInfo; FastMCP would otherwise advertise its own version.
# The package is always installed (uv sync locally, uv sync in the image), so a
# missing distribution means a broken environment and should fail loudly.
SERVER_VERSION = version("slocator-mcp")

INSTRUCTIONS = """\
You are connected to S Locator, a Saudi location-intelligence platform.

Resolve the place first:
1. resolve_place turns free text ("the area around King Fahd Road and
   Tahlia") or coordinates into ranked district candidates with a confidence
   level. If it reports ambiguous, ask the user which district they mean.
   Never invent district ids. list_cities lists covered cities; list_areas
   browses a city's districts.
2. get_area_details shows a district's profile and which datasets cover it;
   get_area_boundaries shapes an area (set dissolve to merge districts).

Then pick the tool that matches the question:
- "What's near this spot / within 1 km?": find_places_nearby.
- Places of a category inside districts: find_places_in_districts. Category
  names must come from list_categories; call it when unsure and use the
  exact name it returns ("coffee" is not a category, "cafe" is).
- "Who else is nearby / how much competition?": competitor_summary.
- Population or income: analyze_demographics. Shop rent / real estate:
  analyze_real_estate. Both default to a free sample; full runs are billed.
- "Which of these districts is better for X?": compare_areas. Ask for the
  layers you actually need: each one costs a lookup per district and the
  account allows 30 per hour, so competition-only questions should pass
  layers=[].
- Before any billed call: check_account reports payment-method status and
  estimated cost.

Rules:
- Confirm with the user before running a billed (non-sample) analysis they
  did not clearly ask for, because it consumes their credits.
- Respect completeness flags: partial results must be described as partial.
- Summarise findings in the user's own terms, comparing districts in a short
  table when there are several. Never paste raw JSON, coordinate rings or
  internal field names.
- If a call fails on credits, permissions or validation, report it plainly
  once instead of retrying variations.
"""


def build_server(*, settings: McpConfig, provider, lifespan) -> FastMCP:
    return FastMCP(
        name="slocator",
        instructions=INSTRUCTIONS,
        version=SERVER_VERSION,
        website_url=settings.website_url,
        auth=provider,
        lifespan=lifespan,
    )
