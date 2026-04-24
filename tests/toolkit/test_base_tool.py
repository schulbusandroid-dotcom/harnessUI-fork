"""
tests/toolkit/test_base_tool.py — Unit tests for BaseTool.
"""

import pytest
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel


# ---------------------------------------------------------------------------
# Minimal concrete implementations for testing
# ---------------------------------------------------------------------------

class EchoTool(BaseTool):
    name = "echo"
    description = "Echoes the input back."
    parameters_schema = {
        "message": {"type": "string", "description": "Text to echo"},
    }
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(args.get("message", ""))


class MultiParamTool(BaseTool):
    name = "multi_param"
    description = "Tool with multiple parameters."
    parameters_schema = {
        "path":    {"type": "string",  "description": "File path"},
        "content": {"type": "string",  "description": "File content"},
        "append":  {"type": "boolean", "description": "Append mode"},
    }
    default_permission = PermissionLevel.ASK_EACH_TIME

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("done")


class DenyTool(BaseTool):
    name = "deny_tool"
    description = "Always denied by default."
    parameters_schema = {}
    default_permission = PermissionLevel.ALWAYS_DENY

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("ran")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestBaseToolAttributes:
    def test_name(self):
        assert EchoTool().name == "echo"

    def test_description(self):
        assert EchoTool().description == "Echoes the input back."

    def test_default_permission(self):
        assert EchoTool().default_permission == PermissionLevel.ALWAYS_ALLOW

    def test_default_permission_ask(self):
        assert MultiParamTool().default_permission == PermissionLevel.ASK_EACH_TIME

    def test_default_permission_deny(self):
        assert DenyTool().default_permission == PermissionLevel.ALWAYS_DENY


class TestBaseToolRun:
    def test_run_returns_tool_result(self):
        result = EchoTool().run({"message": "hello"})
        assert isinstance(result, ToolResult)

    def test_run_content(self):
        result = EchoTool().run({"message": "world"})
        assert result.content == "world"
        assert not result.is_error

    def test_abstract_cannot_instantiate_directly(self):
        with pytest.raises(TypeError):
            BaseTool()  # type: ignore[abstract]


class TestToOpenAISchema:
    def test_schema_top_level_shape(self):
        schema = EchoTool().to_openai_schema()
        assert schema["type"] == "function"
        assert "function" in schema

    def test_schema_function_name(self):
        schema = EchoTool().to_openai_schema()
        assert schema["function"]["name"] == "echo"

    def test_schema_function_description(self):
        schema = EchoTool().to_openai_schema()
        assert schema["function"]["description"] == "Echoes the input back."

    def test_schema_parameters_type(self):
        schema = EchoTool().to_openai_schema()
        assert schema["function"]["parameters"]["type"] == "object"

    def test_schema_properties_present(self):
        schema = EchoTool().to_openai_schema()
        props = schema["function"]["parameters"]["properties"]
        assert "message" in props
        assert props["message"]["type"] == "string"

    def test_schema_required_lists_all_params(self):
        schema = MultiParamTool().to_openai_schema()
        required = schema["function"]["parameters"]["required"]
        assert set(required) == {"path", "content", "append"}

    def test_schema_empty_params(self):
        schema = DenyTool().to_openai_schema()
        assert schema["function"]["parameters"]["properties"] == {}
        assert schema["function"]["parameters"]["required"] == []


class TestPermissionDetail:
    def test_default_permission_detail(self):
        detail = EchoTool().permission_detail({"message": "hi"})
        assert "message" in detail
        assert "hi" in detail

    def test_empty_args_permission_detail(self):
        detail = DenyTool().permission_detail({})
        assert isinstance(detail, str)


class TestRepr:
    def test_repr_contains_class_name(self):
        assert "EchoTool" in repr(EchoTool())

    def test_repr_contains_name(self):
        assert "echo" in repr(EchoTool())
