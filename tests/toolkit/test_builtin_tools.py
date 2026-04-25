"""
tests/toolkit/test_builtin_tools.py — Tests for the three built-in tools.

Covers MathEvaluationTool, ReadFileTool, and WriteFileTool individually,
plus the auto-registration side-effect from importing toolkit.tools.
"""
from __future__ import annotations
import os
import pytest

from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel


# ---------------------------------------------------------------------------
# MathEvaluationTool
# ---------------------------------------------------------------------------

class TestMathEvaluationTool:
    @pytest.fixture
    def tool(self):
        from harness_core.toolkit.tools.math_evaluation import MathEvaluationTool
        return MathEvaluationTool()

    # --- metadata ---

    def test_name(self, tool):
        assert tool.name == "math_evaluate"

    def test_default_permission_always_allow(self, tool):
        assert tool.default_permission == PermissionLevel.ALWAYS_ALLOW

    def test_openai_schema_shape(self, tool):
        schema = tool.to_openai_schema()
        assert schema["type"] == "function"
        assert schema["function"]["name"] == "math_evaluate"
        assert "expression" in schema["function"]["parameters"]["properties"]

    # --- happy path arithmetic ---

    def test_integer_addition(self, tool):
        r = tool.run({"expression": "2 + 3"})
        assert not r.is_error
        assert r.content == "5"

    def test_float_division(self, tool):
        r = tool.run({"expression": "10 / 4"})
        assert not r.is_error
        assert float(r.content) == pytest.approx(2.5)

    def test_operator_precedence(self, tool):
        r = tool.run({"expression": "2 + 3 * 4"})
        assert not r.is_error
        assert r.content == "14"

    def test_parentheses(self, tool):
        r = tool.run({"expression": "(2 + 3) * 4"})
        assert not r.is_error
        assert r.content == "20"

    def test_exponentiation(self, tool):
        r = tool.run({"expression": "2 ** 8"})
        assert not r.is_error
        assert float(r.content) == pytest.approx(256)

    def test_floor_division(self, tool):
        r = tool.run({"expression": "17 // 5"})
        assert not r.is_error
        assert r.content == "3"

    def test_modulo(self, tool):
        r = tool.run({"expression": "17 % 5"})
        assert not r.is_error
        assert r.content == "2"

    def test_unary_negation(self, tool):
        r = tool.run({"expression": "-5 + 3"})
        assert not r.is_error
        assert r.content == "-2"

    # --- safe names ---

    def test_pi_constant(self, tool):
        import math
        r = tool.run({"expression": "pi"})
        assert not r.is_error
        assert float(r.content) == pytest.approx(math.pi)

    def test_sqrt_function(self, tool):
        r = tool.run({"expression": "sqrt(16)"})
        assert not r.is_error
        assert float(r.content) == pytest.approx(4.0)

    def test_abs_function(self, tool):
        r = tool.run({"expression": "abs(-7)"})
        assert not r.is_error
        assert r.content == "7"

    def test_min_max(self, tool):
        r = tool.run({"expression": "max(3, min(5, 2))"})
        assert not r.is_error
        assert r.content == "3"

    # --- errors ---

    def test_empty_expression(self, tool):
        r = tool.run({"expression": ""})
        assert r.is_error

    def test_missing_key(self, tool):
        r = tool.run({})
        assert r.is_error

    def test_syntax_error(self, tool):
        r = tool.run({"expression": "2 +"})
        assert r.is_error
        assert "syntax" in r.error.lower()

    def test_division_by_zero(self, tool):
        r = tool.run({"expression": "1 / 0"})
        assert r.is_error

    def test_unknown_name_blocked(self, tool):
        r = tool.run({"expression": "os.getcwd()"})
        assert r.is_error

    def test_import_blocked(self, tool):
        r = tool.run({"expression": "__import__('os')"})
        assert r.is_error

    def test_string_literal_blocked(self, tool):
        r = tool.run({"expression": "'hello'"})
        assert r.is_error

    # --- permission_detail ---

    def test_permission_detail_shows_expression(self, tool):
        detail = tool.permission_detail({"expression": "1 + 1"})
        assert "1 + 1" in detail


# ---------------------------------------------------------------------------
# ReadFileTool
# ---------------------------------------------------------------------------

class TestReadFileTool:
    @pytest.fixture
    def tool(self):
        from harness_core.toolkit.tools.read_file import ReadFileTool
        return ReadFileTool()

    # --- metadata ---

    def test_name(self, tool):
        assert tool.name == "read_file"

    def test_default_permission_ask(self, tool):
        assert tool.default_permission == PermissionLevel.ASK_EACH_TIME

    # --- happy path ---

    def test_reads_existing_file(self, tool, tmp_path):
        f = tmp_path / "hello.txt"
        f.write_text("Hello, world!", encoding="utf-8")
        r = tool.run({"path": str(f)})
        assert not r.is_error
        assert r.content == "Hello, world!"

    def test_returns_full_content_within_limit(self, tool, tmp_path):
        text = "x" * 500
        f = tmp_path / "data.txt"
        f.write_text(text, encoding="utf-8")
        r = tool.run({"path": str(f)})
        assert not r.is_error
        assert r.content == text

    def test_truncates_large_file(self, tool, tmp_path):
        from harness_core.toolkit.tools.read_file import READ_LIMIT
        text = "a" * (READ_LIMIT + 100)
        f = tmp_path / "big.txt"
        f.write_text(text, encoding="utf-8")
        r = tool.run({"path": str(f)})
        assert not r.is_error
        assert "Truncated" in r.content

    # --- errors ---

    def test_missing_file(self, tool, tmp_path):
        r = tool.run({"path": str(tmp_path / "no_such_file.txt")})
        assert r.is_error
        assert "not found" in r.error.lower()

    def test_empty_path(self, tool):
        r = tool.run({"path": ""})
        assert r.is_error

    def test_missing_key(self, tool):
        r = tool.run({})
        assert r.is_error

    # --- permission_detail ---

    def test_permission_detail_shows_absolute_path(self, tool, tmp_path):
        detail = tool.permission_detail({"path": str(tmp_path / "f.txt")})
        assert str(tmp_path) in detail

    def test_permission_detail_empty_path(self, tool):
        detail = tool.permission_detail({"path": ""})
        assert isinstance(detail, str)


# ---------------------------------------------------------------------------
# WriteFileTool
# ---------------------------------------------------------------------------

class TestWriteFileTool:
    @pytest.fixture
    def tool(self):
        from harness_core.toolkit.tools.write_file import WriteFileTool
        return WriteFileTool()

    # --- metadata ---

    def test_name(self, tool):
        assert tool.name == "write_file"

    def test_default_permission_ask(self, tool):
        assert tool.default_permission == PermissionLevel.ASK_EACH_TIME

    # --- happy path ---

    def test_writes_file(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        r = tool.run({"path": str(dest), "content": "hello"})
        assert not r.is_error
        assert dest.read_text(encoding="utf-8") == "hello"

    def test_success_message_contains_path(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        r = tool.run({"path": str(dest), "content": "data"})
        assert str(dest) in r.content

    def test_overwrites_existing_file(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        dest.write_text("old content", encoding="utf-8")
        r = tool.run({"path": str(dest), "content": "new content"})
        assert not r.is_error
        assert dest.read_text(encoding="utf-8") == "new content"

    def test_creates_parent_directories(self, tool, tmp_path):
        dest = tmp_path / "a" / "b" / "c" / "file.txt"
        r = tool.run({"path": str(dest), "content": "nested"})
        assert not r.is_error
        assert dest.read_text(encoding="utf-8") == "nested"

    def test_empty_content_allowed(self, tool, tmp_path):
        dest = tmp_path / "empty.txt"
        r = tool.run({"path": str(dest), "content": ""})
        assert not r.is_error
        assert dest.read_text(encoding="utf-8") == ""

    # --- errors ---

    def test_empty_path(self, tool):
        r = tool.run({"path": "", "content": "x"})
        assert r.is_error

    def test_missing_path_key(self, tool):
        r = tool.run({"content": "x"})
        assert r.is_error

    # --- permission_detail ---

    def test_permission_detail_shows_path(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        detail = tool.permission_detail({"path": str(dest), "content": "hi"})
        assert str(tmp_path) in detail

    def test_permission_detail_shows_content_preview(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        detail = tool.permission_detail({"path": str(dest), "content": "hello world"})
        assert "hello world" in detail

    def test_permission_detail_truncates_long_content(self, tool, tmp_path):
        dest = tmp_path / "out.txt"
        long_content = "x" * 500
        detail = tool.permission_detail({"path": str(dest), "content": long_content})
        assert "..." in detail


# ---------------------------------------------------------------------------
# Auto-registration via toolkit.tools import
# ---------------------------------------------------------------------------

class TestAutoRegistration:
    def test_math_evaluate_registered(self):
        from harness_core.toolkit.tool_registry import tool_registry
        import harness_core.toolkit.tools  # noqa: F401 — triggers registration
        tool = tool_registry.get("math_evaluate")
        assert tool is not None

    def test_read_file_registered(self):
        from harness_core.toolkit.tool_registry import tool_registry
        import harness_core.toolkit.tools  # noqa: F401
        tool = tool_registry.get("read_file")
        assert tool is not None

    def test_write_file_registered(self):
        from harness_core.toolkit.tool_registry import tool_registry
        import harness_core.toolkit.tools  # noqa: F401
        tool = tool_registry.get("write_file")
        assert tool is not None

    def test_all_three_appear_in_all_names(self):
        from harness_core.toolkit.tool_registry import tool_registry
        import harness_core.toolkit.tools  # noqa: F401
        names = tool_registry.all_names()
        assert "math_evaluate" in names
        assert "read_file"     in names
        assert "write_file"    in names
