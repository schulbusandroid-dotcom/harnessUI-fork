"""
tests/toolkit/test_permission.py — Unit tests for the permission system.

Covers PermissionLevel enum values and the effective_permission resolution
logic on BaseTool (override vs. class-level default).
"""

import pytest
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.tool_result import ToolResult


# ---------------------------------------------------------------------------
# Minimal concrete tools with different default permissions
# ---------------------------------------------------------------------------

class AskTool(BaseTool):
    name = "ask_tool"
    description = "Asks each time"
    parameters_schema = {}
    default_permission = PermissionLevel.ASK_EACH_TIME

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("asked")


class AllowTool(BaseTool):
    name = "allow_tool"
    description = "Always allowed"
    parameters_schema = {}
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("allowed")


class DenyTool(BaseTool):
    name = "deny_tool"
    description = "Always denied"
    parameters_schema = {}
    default_permission = PermissionLevel.ALWAYS_DENY

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("denied")


# ---------------------------------------------------------------------------
# PermissionLevel enum
# ---------------------------------------------------------------------------

class TestPermissionLevel:
    def test_three_levels_exist(self):
        levels = list(PermissionLevel)
        assert len(levels) == 3

    def test_always_allow_value(self):
        assert PermissionLevel.ALWAYS_ALLOW.value == "always_allow"

    def test_ask_each_time_value(self):
        assert PermissionLevel.ASK_EACH_TIME.value == "ask_each_time"

    def test_always_deny_value(self):
        assert PermissionLevel.ALWAYS_DENY.value == "always_deny"

    def test_all_levels_distinct(self):
        levels = {PermissionLevel.ALWAYS_ALLOW, PermissionLevel.ASK_EACH_TIME, PermissionLevel.ALWAYS_DENY}
        assert len(levels) == 3

    def test_lookup_by_value(self):
        assert PermissionLevel("always_allow") == PermissionLevel.ALWAYS_ALLOW
        assert PermissionLevel("ask_each_time") == PermissionLevel.ASK_EACH_TIME
        assert PermissionLevel("always_deny")  == PermissionLevel.ALWAYS_DENY

    def test_invalid_value_raises(self):
        with pytest.raises(ValueError):
            PermissionLevel("unknown")


# ---------------------------------------------------------------------------
# Default permission on BaseTool instances
# ---------------------------------------------------------------------------

class TestDefaultPermission:
    def test_ask_tool_default(self):
        assert AskTool().default_permission == PermissionLevel.ASK_EACH_TIME

    def test_allow_tool_default(self):
        assert AllowTool().default_permission == PermissionLevel.ALWAYS_ALLOW

    def test_deny_tool_default(self):
        assert DenyTool().default_permission == PermissionLevel.ALWAYS_DENY

    def test_base_tool_default_is_ask(self):
        # The base class default protects against tools that forget to declare one
        assert BaseTool.default_permission == PermissionLevel.ASK_EACH_TIME


# ---------------------------------------------------------------------------
# permission_override instance field
# ---------------------------------------------------------------------------

class TestPermissionOverride:
    def test_override_is_none_by_default(self):
        assert AskTool().permission_override is None

    def test_override_is_per_instance(self):
        t1 = AskTool()
        t2 = AskTool()
        t1.permission_override = PermissionLevel.ALWAYS_ALLOW
        assert t2.permission_override is None

    def test_override_does_not_mutate_class(self):
        t = AskTool()
        t.permission_override = PermissionLevel.ALWAYS_DENY
        assert AskTool.default_permission == PermissionLevel.ASK_EACH_TIME

    def test_override_can_be_cleared(self):
        t = AskTool()
        t.permission_override = PermissionLevel.ALWAYS_ALLOW
        t.permission_override = None
        assert t.permission_override is None


# ---------------------------------------------------------------------------
# effective_permission property
# ---------------------------------------------------------------------------

class TestEffectivePermission:
    def test_no_override_returns_default_ask(self):
        assert AskTool().effective_permission == PermissionLevel.ASK_EACH_TIME

    def test_no_override_returns_default_allow(self):
        assert AllowTool().effective_permission == PermissionLevel.ALWAYS_ALLOW

    def test_no_override_returns_default_deny(self):
        assert DenyTool().effective_permission == PermissionLevel.ALWAYS_DENY

    def test_override_allow_beats_ask_default(self):
        t = AskTool()
        t.permission_override = PermissionLevel.ALWAYS_ALLOW
        assert t.effective_permission == PermissionLevel.ALWAYS_ALLOW

    def test_override_deny_beats_ask_default(self):
        t = AskTool()
        t.permission_override = PermissionLevel.ALWAYS_DENY
        assert t.effective_permission == PermissionLevel.ALWAYS_DENY

    def test_override_deny_beats_allow_default(self):
        t = AllowTool()
        t.permission_override = PermissionLevel.ALWAYS_DENY
        assert t.effective_permission == PermissionLevel.ALWAYS_DENY

    def test_override_allow_beats_deny_default(self):
        t = DenyTool()
        t.permission_override = PermissionLevel.ALWAYS_ALLOW
        assert t.effective_permission == PermissionLevel.ALWAYS_ALLOW

    def test_clearing_override_restores_default(self):
        t = AskTool()
        t.permission_override = PermissionLevel.ALWAYS_ALLOW
        t.permission_override = None
        assert t.effective_permission == PermissionLevel.ASK_EACH_TIME

    def test_effective_permission_independent_across_instances(self):
        t1 = AskTool()
        t2 = AskTool()
        t1.permission_override = PermissionLevel.ALWAYS_ALLOW
        assert t1.effective_permission == PermissionLevel.ALWAYS_ALLOW
        assert t2.effective_permission == PermissionLevel.ASK_EACH_TIME
