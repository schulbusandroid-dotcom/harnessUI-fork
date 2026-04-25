"""
tests/toolkit/test_tool_registry.py — Unit tests for ToolRegistry.

Each test uses a fresh ToolRegistry instance to avoid cross-test pollution.
The module-level tool_registry singleton is not used here.
"""

import pytest
from harness_core.toolkit.tool_registry import ToolRegistry
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel


# ---------------------------------------------------------------------------
# Minimal tools for testing
# ---------------------------------------------------------------------------

class ToolAlpha(BaseTool):
    name = "alpha"
    description = "Alpha tool"
    parameters_schema = {"value": {"type": "string", "description": "A value"}}
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("alpha")


class ToolBeta(BaseTool):
    name = "beta"
    description = "Beta tool"
    parameters_schema = {}
    default_permission = PermissionLevel.ASK_EACH_TIME

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("beta")


class ToolGamma(BaseTool):
    name = "gamma"
    description = "Gamma tool"
    parameters_schema = {"x": {"type": "number"}, "y": {"type": "number"}}
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("gamma")


class UnnamedTool(BaseTool):
    name = ""
    description = "Has no name"
    parameters_schema = {}

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestRegister:
    def test_register_single(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        assert reg.get("alpha") is not None

    def test_registered_instance_is_base_tool(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        assert isinstance(reg.get("alpha"), BaseTool)

    def test_register_multiple(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        reg.register(ToolBeta)
        assert reg.get("alpha") is not None
        assert reg.get("beta") is not None

    def test_double_register_raises(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        with pytest.raises(ValueError, match="already registered"):
            reg.register(ToolAlpha)

    def test_unnamed_tool_raises(self):
        reg = ToolRegistry()
        with pytest.raises(ValueError, match="name is empty"):
            reg.register(UnnamedTool)


class TestGet:
    def test_get_known(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        tool = reg.get("alpha")
        assert tool is not None
        assert tool.name == "alpha"

    def test_get_unknown_returns_none(self):
        reg = ToolRegistry()
        assert reg.get("nonexistent") is None

    def test_get_before_registration_returns_none(self):
        reg = ToolRegistry()
        assert reg.get("alpha") is None


class TestAllTools:
    def test_empty_registry(self):
        reg = ToolRegistry()
        assert reg.all_tools() == []

    def test_all_tools_returns_all(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        reg.register(ToolBeta)
        names = {t.name for t in reg.all_tools()}
        assert names == {"alpha", "beta"}

    def test_all_names(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        reg.register(ToolBeta)
        assert set(reg.all_names()) == {"alpha", "beta"}

    def test_registration_order_preserved(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        reg.register(ToolBeta)
        reg.register(ToolGamma)
        assert reg.all_names() == ["alpha", "beta", "gamma"]


class TestOpenAISchemas:
    def test_single_schema(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        schemas = reg.openai_schemas(["alpha"])
        assert len(schemas) == 1
        assert schemas[0]["function"]["name"] == "alpha"

    def test_multiple_schemas(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        reg.register(ToolBeta)
        schemas = reg.openai_schemas(["alpha", "beta"])
        names = {s["function"]["name"] for s in schemas}
        assert names == {"alpha", "beta"}

    def test_unknown_name_skipped(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        schemas = reg.openai_schemas(["nonexistent"])
        assert schemas == []

    def test_mix_known_and_unknown(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        schemas = reg.openai_schemas(["alpha", "ghost"])
        assert len(schemas) == 1
        assert schemas[0]["function"]["name"] == "alpha"

    def test_empty_names_list(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        assert reg.openai_schemas([]) == []

    def test_schema_shape_is_valid(self):
        reg = ToolRegistry()
        reg.register(ToolGamma)
        schema = reg.openai_schemas(["gamma"])[0]
        assert schema["type"] == "function"
        assert "function" in schema
        fn = schema["function"]
        assert fn["name"] == "gamma"
        assert "parameters" in fn
        assert fn["parameters"]["type"] == "object"
        assert set(fn["parameters"]["required"]) == {"x", "y"}


class TestRepr:
    def test_repr_empty(self):
        reg = ToolRegistry()
        assert "ToolRegistry" in repr(reg)
        assert "[]" in repr(reg)

    def test_repr_with_tools(self):
        reg = ToolRegistry()
        reg.register(ToolAlpha)
        assert "alpha" in repr(reg)
