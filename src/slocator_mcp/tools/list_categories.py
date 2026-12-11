"""list_categories: the exact category names a search accepts.

The search tools only accept names from the platform's own vocabulary.
Publishing that list lets the model map a user's words ("coffee") onto the
real name ("cafe") itself, instead of the server guessing at a mapping.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from .annotations import read_only
from .categories import known_categories, normalise_category
from .context import ToolContext


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("List Categories"))
    async def list_categories(query: str = "") -> Any:
        """List the exact place categories this platform can search.

        Call this before searching when you are unsure of a category name:
        find_places_in_districts, find_places_nearby, competitor_summary and
        compare_areas only accept names from this list. ``query`` filters by
        substring, so "coffee" returns ``cafe`` and ``coffee_shop``.
        """
        vocabulary = await known_categories(ctx)
        if not vocabulary:
            return ctx.finish(
                {
                    "query": query or None,
                    "total_count": 0,
                    "categories": [],
                    "note": "The category list is unavailable right now. "
                    "Try again shortly.",
                }
            )

        names = sorted(vocabulary)
        if query.strip():
            needle = normalise_category(query)
            names = [name for name in names if needle in name]
        return ctx.finish(
            {
                "query": query or None,
                "total_count": len(names),
                "categories": names,
            }
        )
