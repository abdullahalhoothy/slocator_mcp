"""Tool registry: the single place that decides which tools exist.

Each entry is a module exposing ``register(mcp, ctx)``. To add a tool, drop a
new module in this package and add it here; to remove one, delete its line
(and optionally the file). Nothing else needs to change — ``app.py`` only
calls :func:`register_all_tools`.
"""

from __future__ import annotations

from fastmcp import FastMCP

from . import (
    analyze_area,
    area_boundaries,
    area_details,
    check_account,
    compare_areas,
    competitor_summary,
    find_places,
    list_areas,
    list_categories,
    list_cities,
    resolve_place,
)
from .context import ToolContext

TOOL_MODULES = [
    resolve_place,
    list_areas,
    area_details,
    area_boundaries,
    find_places,
    list_categories,
    list_cities,
    competitor_summary,
    analyze_area,
    compare_areas,
    check_account,
]


def register_all_tools(mcp: FastMCP, ctx: ToolContext) -> None:
    for module in TOOL_MODULES:
        module.register(mcp, ctx)
