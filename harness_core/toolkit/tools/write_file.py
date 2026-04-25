"""
toolkit/tools/write_file.py — Writes text content to a file on disk.

Creates any missing parent directories. Overwrites existing files.
The permission dialog shows the resolved absolute path and a content preview
so the user knows exactly what will be written where.
"""
from __future__ import annotations
import os

from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.tool_result import ToolResult

_PREVIEW_LIMIT = 200


class WriteFileTool(BaseTool):
    name        = "write_file"
    description = (
        "Writes text content to a file, creating parent directories as needed. "
        "Overwrites the file if it already exists."
    )
    parameters_schema = {
        "path": {
            "type": "string",
            "description": "Destination file path (absolute or relative to CWD).",
        },
        "content": {
            "type": "string",
            "description": "Text content to write to the file.",
        },
    }
    default_permission = PermissionLevel.ASK_EACH_TIME

    def permission_detail(self, args: dict) -> str:
        path    = args.get("path", "")
        content = args.get("content", "")
        resolved = os.path.abspath(path) if path else ""
        preview  = content[:_PREVIEW_LIMIT]
        if len(content) > _PREVIEW_LIMIT:
            preview += "..."
        return f"Write file: {resolved}\n\nContent preview:\n{preview}"

    def run(self, args: dict) -> ToolResult:
        path    = args.get("path", "").strip()
        content = args.get("content", "")

        if not path:
            return ToolResult.fail("No file path provided.")

        resolved = os.path.abspath(path)
        try:
            os.makedirs(os.path.dirname(resolved) or ".", exist_ok=True)
            with open(resolved, "w", encoding="utf-8") as fh:
                fh.write(content)
        except PermissionError:
            return ToolResult.fail(f"Permission denied: {resolved}")
        except OSError as exc:
            return ToolResult.fail(f"Could not write file: {exc}")

        return ToolResult.ok(f"Successfully wrote {len(content):,} characters to {resolved}")
