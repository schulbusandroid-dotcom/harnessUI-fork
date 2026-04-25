"""
tests/toolkit/test_tool_result.py — Unit tests for ToolResult.
"""

import pytest
from harness_core.toolkit.tool_result import ToolResult


class TestToolResultConstruction:
    def test_default_is_success(self):
        r = ToolResult(content="hello")
        assert r.content == "hello"
        assert r.error is None
        assert r.is_error is False

    def test_empty_defaults(self):
        r = ToolResult()
        assert r.content == ""
        assert r.error is None
        assert r.is_error is False

    def test_error_result(self):
        r = ToolResult(error="something broke", is_error=True)
        assert r.is_error is True
        assert r.error == "something broke"
        assert r.content == ""

    def test_is_error_without_message_raises(self):
        with pytest.raises(ValueError, match="non-empty error message"):
            ToolResult(is_error=True)

    def test_is_error_with_empty_string_raises(self):
        with pytest.raises(ValueError):
            ToolResult(error="", is_error=True)


class TestToolResultConstructors:
    def test_ok(self):
        r = ToolResult.ok("result text")
        assert r.content == "result text"
        assert r.is_error is False
        assert r.error is None

    def test_fail(self):
        r = ToolResult.fail("file not found")
        assert r.is_error is True
        assert r.error == "file not found"
        assert r.content == ""

    def test_ok_empty_string(self):
        r = ToolResult.ok("")
        assert r.content == ""
        assert r.is_error is False


class TestToolResultRepr:
    def test_repr_success(self):
        r = ToolResult.ok("answer is 42")
        assert "ok" in repr(r)
        assert "answer is 42" in repr(r)

    def test_repr_error(self):
        r = ToolResult.fail("oops")
        assert "ERROR" in repr(r)
        assert "oops" in repr(r)
