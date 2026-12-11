"""Tool annotations shared by every tool module.

The directory policy names ``title`` as a tool annotation, while the MCP schema
also allows a top-level ``Tool.title``; clients differ in which one they read,
so both are populated.

The helpers return keyword arguments for ``mcp.tool``::

    @mcp.tool(**read_only("List Categories"))
    async def list_categories(...): ...
"""

from __future__ import annotations

from typing import Any

from mcp.types import ToolAnnotations

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
# A full (non-sample) analysis consumes the user's credits, so it is not
# read-only and must be confirmed by the user before running.
BILLABLE = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)


def _kwargs(title: str, base: ToolAnnotations) -> dict[str, Any]:
    return {"title": title, "annotations": base.model_copy(update={"title": title})}


def read_only(title: str) -> dict[str, Any]:
    """Describe a tool that changes no platform data and is safe to repeat."""
    return _kwargs(title, READ_ONLY)


def billable(title: str) -> dict[str, Any]:
    """Describe a tool that can spend the user's credits when not sampling."""
    return _kwargs(title, BILLABLE)
