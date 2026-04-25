"""
toolkit/tools/read_file.py — Reads a text file from disk.

Returns up to READ_LIMIT characters. Paths are resolved relative to the
current working directory. The permission dialog shows the resolved path
so the user can see exactly what file the agent wants to access.
"""
from __future__ import annotations
import os

from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.tool_result import ToolResult

READ_LIMIT = 10_000


class ReadFileTool(BaseTool):
    name        = "read_file"
    description = (
        "Reads the contents of a text file and returns them as a string. "
        f"Returns at most {READ_LIMIT:,} characters."
    )
    parameters_schema = {
        "path": {
            "type": "string",
            "description": "Path to the file to read (absolute or relative to CWD).",
        },
    }
    default_permission = PermissionLevel.ASK_EACH_TIME

    def permission_detail(self, args: dict) -> str:
        path = args.get("path", "")
        resolved = os.path.abspath(path) if path else ""
        return f"Read file: {resolved}"

    def run(self, args: dict) -> ToolResult:
        path = args.get("path", "").strip()
        if not path:
            return ToolResult.fail("No file path provided.")

        resolved = os.path.abspath(path)
        try:
            with open(resolved, encoding="utf-8", errors="replace") as fh:
                content = fh.read(READ_LIMIT)
        except FileNotFoundError:
            return ToolResult.fail(f"File not found: {resolved}")
        except PermissionError:
            return ToolResult.fail(f"Permission denied: {resolved}")
        except OSError as exc:
            return ToolResult.fail(f"Could not read file: {exc}")

        truncated = len(content) == READ_LIMIT
        if truncated:
            content += f"\n\n[Truncated: file exceeds {READ_LIMIT:,} characters]"
        return ToolResult.ok(content)
