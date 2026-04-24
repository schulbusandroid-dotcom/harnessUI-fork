"""
toolkit/permission.py — Permission levels controlling tool execution.

Each tool declares a default_permission. The agent block can override it
per-tool in its configuration. At dispatch time, the effective permission
determines whether execution proceeds, is blocked, or requires user approval.
"""

from enum import Enum


class PermissionLevel(Enum):
    ALWAYS_ALLOW = "always_allow"   # execute without asking
    ASK_EACH_TIME = "ask_each_time" # show permission dialog before each call
    ALWAYS_DENY = "always_deny"     # refuse unconditionally
