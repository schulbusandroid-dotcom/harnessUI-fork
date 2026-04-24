"""
toolkit/tool_result.py — Result type returned by every tool.
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class ToolResult:
    """
    The value returned by BaseTool.run().

    A result is either a success (is_error=False, content holds the output)
    or a failure (is_error=True, error holds the reason). The agent receives
    both variants as a tool-role message and decides how to proceed.

    Fields
    ------
    content   : the output text on success; empty string on error
    error     : the human-readable error description; None on success
    is_error  : True when the tool failed
    """

    content: str = ""
    error: str | None = None
    is_error: bool = False

    def __post_init__(self) -> None:
        if self.is_error and not self.error:
            raise ValueError("ToolResult with is_error=True must have a non-empty error message")

    # ------------------------------------------------------------------
    # Convenience constructors
    # ------------------------------------------------------------------

    @classmethod
    def ok(cls, content: str) -> "ToolResult":
        """Return a successful result."""
        return cls(content=content)

    @classmethod
    def fail(cls, error: str) -> "ToolResult":
        """Return a failure result."""
        return cls(error=error, is_error=True)

    def __repr__(self) -> str:
        if self.is_error:
            return f"<ToolResult ERROR {self.error!r}>"
        preview = self.content[:40].replace("\n", " ")
        return f"<ToolResult ok {preview!r}>"
