"""
harness_core/toolkit — Tool execution framework for AgentBlock.

Public API
----------
    from harness_core.toolkit import (
        BaseTool,
        ToolResult,
        ToolRegistry,
        tool_registry,
        PermissionLevel,
    )

Importing this package also imports harness_core.toolkit.tools, which
registers all built-in tools with the singleton tool_registry.
"""

from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.tool_registry import ToolRegistry, tool_registry

# Trigger built-in tool registration.
import harness_core.toolkit.tools  # noqa: F401  (side-effect import)

__all__ = [
    "ToolResult",
    "PermissionLevel",
    "BaseTool",
    "ToolRegistry",
    "tool_registry",
]
