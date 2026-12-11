"""MCP tool surface: one module per tool, wired through the registry."""

from .context import ToolContext
from .registry import TOOL_MODULES, register_all_tools

__all__ = ["TOOL_MODULES", "ToolContext", "register_all_tools"]
