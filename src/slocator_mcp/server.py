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

Find the area first:
1. list_cities lists the cities this platform covers; list_areas browses a
   city's districts and returns their ids. The platform understands
   district-level areas only, so use your own knowledge of Saudi geography
   to map the place the user names onto a city and district, and ask the
   user when it is unclear. Never invent district ids.
2. get_area_details shows a district's profile; get_area_boundaries shapes
   an area (set dissolve to merge districts).

Then pick the tool that matches the question:
- "What's near this spot / within 1 km?": place_stats_nearby.
- "How many / how well rated are the cafes in these districts?":
  place_stats_in_districts. Both place tools return aggregates only — the
  count, rating statistics, review volume, price-level counts and the three
  highest-rated names — never the full list of places. Category names must
  come from list_categories; call it when unsure and use the exact name it
  returns ("coffee" is not a category, "cafe" is).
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
