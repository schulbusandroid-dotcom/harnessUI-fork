"""
toolkit/base_tool.py — Abstract base class for all toolkit tools.

To create a new tool:
  1. Subclass BaseTool
  2. Set class attributes: name, description, parameters_schema, default_permission
  3. Implement run(args) -> ToolResult
  4. Register with tool_registry.register(YourTool)

The parameters_schema dict maps parameter names to JSON Schema property
objects ({"type": "string", "description": "..."}). All declared parameters
are treated as required. to_openai_schema() builds the full OpenAI tool
schema from these fields automatically.
"""

from __future__ import annotations
from abc import ABC, abstractmethod

from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel


class BaseTool(ABC):
    """
    Abstract base for all tools usable by an AgentBlock.

    Class attributes (set in subclasses)
    -------------------------------------
    name               : unique tool identifier, used by the LLM to call it
    description        : plain-English description passed to the LLM
    parameters_schema  : dict mapping param name -> JSON Schema property dict
    default_permission : PermissionLevel applied unless overridden per-agent
    """

    name: str = ""
    description: str = ""
    parameters_schema: dict = {}
    default_permission: PermissionLevel = PermissionLevel.ASK_EACH_TIME

    @abstractmethod
    def run(self, args: dict) -> ToolResult:
        """Execute the tool with the given arguments and return a ToolResult."""
        ...

    # ------------------------------------------------------------------
    # OpenAI schema
    # ------------------------------------------------------------------

    def to_openai_schema(self) -> dict:
        """
        Return the OpenAI-compatible tool schema for this tool.
        All keys in parameters_schema are listed as required.
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.parameters_schema,
                    "required": list(self.parameters_schema.keys()),
                },
            },
        }

    # ------------------------------------------------------------------
    # Permission helpers
    # ------------------------------------------------------------------

    def permission_detail(self, args: dict) -> str:
        """
        Human-readable detail string shown in the permission dialog.
        Override in subclasses to show relevant context (e.g. the file path).
        """
        return ", ".join(f"{k}={v!r}" for k, v in args.items())

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name!r}>"
