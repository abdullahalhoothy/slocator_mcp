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
1. list_areas turns a place name into district ids. Never invent district ids.
2. get_area_details inspects one district; get_area_boundaries shapes an area
   (set dissolve to merge several districts into a single outline).

Then pick the tool that matches the question:
- Demographics, spending power, population or property context: analyze_area.
  Enable only the dimensions the user asked about.
- Competitors, category density or "who else is nearby": find_places with the
  platform's boolean category filter, for example "coffee OR cafe".
- A combined area: get_area_boundaries with dissolve, then pass that geometry to
  analyze_area or find_places.

Rules:
- Confirm with the user before running an analysis they did not clearly ask for,
  because analyses can consume their credits.
- Summarise findings in the user's own terms, comparing districts in a short
  table when there are several. Never paste raw JSON, coordinate rings or
  internal field names.
- If a call fails on credits, permissions or validation, report it plainly once
  instead of retrying variations.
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
