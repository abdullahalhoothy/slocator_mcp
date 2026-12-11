"""list_cities: the cities this platform covers.

Published from the platform's own city table rather than a hardcoded tuple, so
a newly supported city is discoverable without a server change.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from .annotations import read_only
from .context import DEFAULT_COUNTRY, ToolContext
from .districts import known_cities


def register(mcp: FastMCP, ctx: ToolContext) -> None:
    @mcp.tool(**read_only("List Cities"))
    async def list_cities(country_name: str = DEFAULT_COUNTRY) -> Any:
        """List the cities this platform has data for.

        Every area tool needs a ``city_name``; call this when you are unsure
        which cities are covered before asking the user to choose.
        """
        cities = await known_cities(ctx, country_name)
        if not cities:
            return ctx.finish(
                {
                    "country_name": country_name,
                    "total_count": 0,
                    "cities": [],
                    "note": "The city list is unavailable right now. "
                    "Ask the user which city they mean.",
                }
            )
        return ctx.finish(
            {
                "country_name": country_name,
                "total_count": len(cities),
                "cities": cities,
            }
        )
