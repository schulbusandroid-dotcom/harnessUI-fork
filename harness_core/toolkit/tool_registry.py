"""
toolkit/tool_registry.py — Global registry mapping tool names to instances.

Tools are registered by class. The registry creates and holds one instance
per class. Agents reference tools by name; the registry resolves the name to
the live instance at dispatch time.

Usage
-----
    from harness_core.toolkit.tool_registry import tool_registry

    tool_registry.register(MyTool)           # register at import time
    tool = tool_registry.get("my_tool")      # look up by name
    schemas = tool_registry.openai_schemas(["my_tool"])  # build API payload
"""

from __future__ import annotations
from typing import Type

from harness_core.toolkit.base_tool import BaseTool


class ToolRegistry:
    """
    Stores one instance per registered tool class, keyed by tool.name.

    All mutation (register) is expected to happen at module import time,
    before any pipeline runs. Lookup (get, all_tools, openai_schemas) is
    read-only and safe to call from any thread.
    """

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, tool_class: Type[BaseTool]) -> None:
        """
        Instantiate tool_class and store it.
        Raises ValueError if a tool with the same name is already registered.
        """
        instance = tool_class()
        if not instance.name:
            raise ValueError(
                f"{tool_class.__name__}.name is empty — set a non-empty name before registering"
            )
        if instance.name in self._tools:
            raise ValueError(
                f"Tool '{instance.name}' is already registered "
                f"(from {type(self._tools[instance.name]).__name__})"
            )
        self._tools[instance.name] = instance

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, name: str) -> BaseTool | None:
        """Return the tool instance for name, or None if not registered."""
        return self._tools.get(name)

    def all_tools(self) -> list[BaseTool]:
        """Return all registered tool instances in registration order."""
        return list(self._tools.values())

    def all_names(self) -> list[str]:
        """Return all registered tool names in registration order."""
        return list(self._tools.keys())

    # ------------------------------------------------------------------
    # Schema generation
    # ------------------------------------------------------------------

    def openai_schemas(self, names: list[str]) -> list[dict]:
        """
        Return OpenAI tool schemas for the requested tool names.
        Names that are not registered are silently skipped.
        """
        schemas = []
        for name in names:
            tool = self._tools.get(name)
            if tool is not None:
                schemas.append(tool.to_openai_schema())
        return schemas

    def __repr__(self) -> str:
        return f"<ToolRegistry tools={list(self._tools.keys())}>"


# Module-level singleton — import this everywhere.
tool_registry = ToolRegistry()
