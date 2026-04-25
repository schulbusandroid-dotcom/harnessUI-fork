"""
tests/toolkit/test_agent_tool_dispatch.py — Unit tests for AgentBlock tool dispatch.

Uses a scripted fake openai module (same monkeypatch pattern as test_blocks.py)
and an injected fresh ToolRegistry so the global singleton is never polluted.
"""

from __future__ import annotations
import json
import sys
import types

import pytest

from harness_core.blocks.agent_block import AgentBlock
from harness_core.message import make_message
from harness_core.toolkit.tool_registry import ToolRegistry
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.tool_result import ToolResult
from harness_core.toolkit.permission import PermissionLevel


# ---------------------------------------------------------------------------
# Fake OpenAI helpers
# ---------------------------------------------------------------------------

def _text_response(text: str):
    msg = types.SimpleNamespace(content=text, tool_calls=None)
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def _tool_call_response(tool_name: str, arguments: dict, call_id: str = "call_1"):
    tc = types.SimpleNamespace(
        id=call_id,
        type="function",
        function=types.SimpleNamespace(
            name=tool_name,
            arguments=json.dumps(arguments),
        ),
    )
    msg = types.SimpleNamespace(content=None, tool_calls=[tc])
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def _patch_openai(monkeypatch, responses: list):
    """Inject a fake openai module that returns responses in sequence."""
    it = iter(responses)

    class FakeCompletions:
        captured_kwargs: list = []

        def create(self, **kw):
            self.captured_kwargs.append(kw)
            return next(it)

    completions = FakeCompletions()

    class FakeChat:
        pass

    FakeChat.completions = completions

    class FakeClient:
        def __init__(self, **kw):
            pass
        chat = FakeChat()

    fake_mod = types.ModuleType("openai")
    fake_mod.OpenAI = FakeClient
    monkeypatch.setitem(sys.modules, "openai", fake_mod)
    return completions  # caller can inspect captured_kwargs


# ---------------------------------------------------------------------------
# Tool implementations for testing
# ---------------------------------------------------------------------------

class AddTool(BaseTool):
    name = "add"
    description = "Adds two numbers."
    parameters_schema = {
        "a": {"type": "number", "description": "First operand"},
        "b": {"type": "number", "description": "Second operand"},
    }
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(str(args["a"] + args["b"]))


class EchoTool(BaseTool):
    name = "echo"
    description = "Echoes text back."
    parameters_schema = {"text": {"type": "string", "description": "Text to echo"}}
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(args["text"])


class DeniedTool(BaseTool):
    name = "denied_tool"
    description = "Always denied."
    parameters_schema = {}
    default_permission = PermissionLevel.ALWAYS_DENY

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok("should not reach here")


class AskTool(BaseTool):
    name = "ask_tool"
    description = "Requires approval."
    parameters_schema = {"value": {"type": "string"}}
    default_permission = PermissionLevel.ASK_EACH_TIME

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(f"approved: {args['value']}")


class BrokenTool(BaseTool):
    name = "broken_tool"
    description = "Always raises."
    parameters_schema = {}
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        raise RuntimeError("tool internal error")


# ---------------------------------------------------------------------------
# Fixture: fresh registry + configured block
# ---------------------------------------------------------------------------

@pytest.fixture()
def registry():
    reg = ToolRegistry()
    reg.register(AddTool)
    reg.register(EchoTool)
    reg.register(DeniedTool)
    reg.register(AskTool)
    reg.register(BrokenTool)
    return reg


@pytest.fixture()
def block(registry):
    b = AgentBlock(name="TestAgent")
    b._tool_registry = registry
    return b


def _run(block, monkeypatch, responses, msgs=None):
    _patch_openai(monkeypatch, responses)
    if msgs is None:
        msgs = [make_message("user", "hello", "src")]
    inputs = {block.input_nodes[0].node_id: msgs}
    return block.run(inputs)


# ---------------------------------------------------------------------------
# Defaults and serialisation
# ---------------------------------------------------------------------------

class TestDefaults:
    def test_enabled_tools_default_empty(self):
        assert AgentBlock().enabled_tools == []

    def test_tool_max_iterations_default(self):
        assert AgentBlock().tool_max_iterations == 10

    def test_on_permission_required_default_none(self):
        assert AgentBlock()._on_permission_required is None

    def test_serialise_round_trip_with_tools(self):
        b = AgentBlock()
        b.enabled_tools = ["add", "echo"]
        b.tool_max_iterations = 5
        d = b.to_dict()
        b2 = AgentBlock.from_dict(d)
        assert b2.enabled_tools == ["add", "echo"]
        assert b2.tool_max_iterations == 5

    def test_serialise_round_trip_empty_tools(self):
        b = AgentBlock()
        d = b.to_dict()
        b2 = AgentBlock.from_dict(d)
        assert b2.enabled_tools == []
        assert b2.tool_max_iterations == 10


# ---------------------------------------------------------------------------
# Regression: no tools — identical behaviour to before
# ---------------------------------------------------------------------------

class TestNoTools:
    def test_no_tools_produces_single_reply(self, block, monkeypatch):
        out = _run(block, monkeypatch, [_text_response("pong")])
        msgs = out[block.output_nodes[0].node_id]
        assert msgs[-1].role == "assistant"
        assert msgs[-1].content == "pong"

    def test_no_tools_not_passed_to_api(self, block, monkeypatch):
        completions = _patch_openai(monkeypatch, [_text_response("ok")])
        inputs = {block.input_nodes[0].node_id: [make_message("user", "hi", "src")]}
        block.run(inputs)
        assert "tools" not in completions.captured_kwargs[0]

    def test_original_messages_preserved(self, block, monkeypatch):
        msgs = [make_message("user", f"m{i}", "src") for i in range(3)]
        out = _run(block, monkeypatch, [_text_response("reply")], msgs=msgs)
        result = out[block.output_nodes[0].node_id]
        assert len(result) == 4   # 3 original + 1 reply


# ---------------------------------------------------------------------------
# Tool calling — happy path
# ---------------------------------------------------------------------------

class TestToolCallHappyPath:
    def test_tools_passed_to_api(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        completions = _patch_openai(
            monkeypatch,
            [
                _tool_call_response("add", {"a": 1, "b": 2}),
                _text_response("The answer is 3."),
            ],
        )
        inputs = {block.input_nodes[0].node_id: [make_message("user", "add 1+2", "src")]}
        block.run(inputs)
        assert "tools" in completions.captured_kwargs[0]

    def test_single_tool_call_then_text(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("add", {"a": 3, "b": 4}),
                _text_response("The answer is 7."),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        roles = [m.role for m in msgs]
        # user, assistant(tool_calls), tool(result), assistant(final)
        assert roles[-3] == "assistant"  # tool-call message
        assert roles[-2] == "tool"       # tool result
        assert roles[-1] == "assistant"  # final text
        assert msgs[-1].content == "The answer is 7."
        assert msgs[-2].content == "7"   # add result

    def test_tool_result_has_correct_tool_call_id(self, block, monkeypatch):
        block.enabled_tools = ["echo"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("echo", {"text": "hello"}, call_id="call_xyz"),
                _text_response("Done."),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert tool_msg.tool_call_id == "call_xyz"

    def test_multi_tool_calls_same_round(self, block, monkeypatch):
        """LLM requests two tools in one response (parallel tool calls)."""
        tc1 = types.SimpleNamespace(
            id="call_a", type="function",
            function=types.SimpleNamespace(name="add", arguments='{"a":1,"b":2}'),
        )
        tc2 = types.SimpleNamespace(
            id="call_b", type="function",
            function=types.SimpleNamespace(name="echo", arguments='{"text":"hi"}'),
        )
        msg = types.SimpleNamespace(content=None, tool_calls=[tc1, tc2])
        parallel_resp = types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=msg)]
        )
        out = _run(
            block,
            monkeypatch,
            [parallel_resp, _text_response("Done.")],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msgs = [m for m in msgs if m.role == "tool"]
        assert len(tool_msgs) == 2
        contents = {m.content for m in tool_msgs}
        assert "3" in contents
        assert "hi" in contents

    def test_two_sequential_tool_rounds(self, block, monkeypatch):
        block.enabled_tools = ["add", "echo"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("add",  {"a": 10, "b": 20}, call_id="c1"),
                _tool_call_response("echo", {"text": "done"},   call_id="c2"),
                _text_response("All done."),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        assert msgs[-1].content == "All done."
        tool_msgs = [m for m in msgs if m.role == "tool"]
        assert len(tool_msgs) == 2

    def test_api_called_correct_number_of_times(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        completions = _patch_openai(
            monkeypatch,
            [
                _tool_call_response("add", {"a": 1, "b": 1}),
                _tool_call_response("add", {"a": 2, "b": 2}),
                _text_response("Done."),
            ],
        )
        inputs = {block.input_nodes[0].node_id: [make_message("user", "go", "src")]}
        block.run(inputs)
        assert len(completions.captured_kwargs) == 3


# ---------------------------------------------------------------------------
# Permission handling
# ---------------------------------------------------------------------------

class TestPermission:
    def test_always_deny_returns_error_content(self, block, monkeypatch):
        block.enabled_tools = ["denied_tool"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("denied_tool", {}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "not permitted" in tool_msg.content

    def test_ask_each_time_no_callback_defaults_deny(self, block, monkeypatch):
        block.enabled_tools = ["ask_tool"]
        block._on_permission_required = None  # no callback → safe deny
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("ask_tool", {"value": "x"}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "permission denied" in tool_msg.content.lower()

    def test_ask_each_time_callback_denies(self, block, monkeypatch):
        block.enabled_tools = ["ask_tool"]
        block._on_permission_required = lambda *_: False
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("ask_tool", {"value": "x"}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "permission denied" in tool_msg.content.lower()

    def test_ask_each_time_callback_allows(self, block, monkeypatch):
        block.enabled_tools = ["ask_tool"]
        block._on_permission_required = lambda *_: True
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("ask_tool", {"value": "hello"}),
                _text_response("Got it."),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert tool_msg.content == "approved: hello"

    def test_permission_callback_receives_correct_args(self, block, monkeypatch):
        block.enabled_tools = ["ask_tool"]
        captured = {}
        def cb(block_id, tool_name, description, details):
            captured.update(
                block_id=block_id, tool_name=tool_name,
                description=description, details=details,
            )
            return True
        block._on_permission_required = cb
        _run(
            block,
            monkeypatch,
            [
                _tool_call_response("ask_tool", {"value": "test"}),
                _text_response("ok"),
            ],
        )
        assert captured["tool_name"] == "ask_tool"
        assert captured["block_id"] == block.block_id


# ---------------------------------------------------------------------------
# Error cases in dispatch
# ---------------------------------------------------------------------------

class TestDispatchErrors:
    def test_unknown_tool_returns_error(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("nonexistent_tool", {}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "unknown tool" in tool_msg.content.lower()

    def test_invalid_json_arguments_returns_error(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        bad_tc = types.SimpleNamespace(
            id="bad", type="function",
            function=types.SimpleNamespace(name="add", arguments="NOT_JSON"),
        )
        bad_msg = types.SimpleNamespace(content=None, tool_calls=[bad_tc])
        bad_resp = types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=bad_msg)]
        )
        out = _run(block, monkeypatch, [bad_resp, _text_response("ok")])
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "could not parse" in tool_msg.content.lower()

    def test_missing_required_arg_returns_error(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        # "add" requires "a" and "b"; only pass "a"
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("add", {"a": 1}),  # missing "b"
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "missing required" in tool_msg.content.lower()

    def test_tool_exception_returns_error(self, block, monkeypatch):
        block.enabled_tools = ["broken_tool"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("broken_tool", {}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert "tool internal error" in tool_msg.content

    def test_tool_error_result_is_surfaced(self, block, registry, monkeypatch):
        """A tool that returns ToolResult.fail() sends its error as content."""
        class FailTool(BaseTool):
            name = "fail_tool"
            description = "Returns a failure result."
            parameters_schema = {}
            default_permission = PermissionLevel.ALWAYS_ALLOW
            def run(self, args): return ToolResult.fail("something went wrong")

        registry.register(FailTool)
        block.enabled_tools = ["fail_tool"]
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("fail_tool", {}),
                _text_response("ok"),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        tool_msg = next(m for m in msgs if m.role == "tool")
        assert tool_msg.content == "something went wrong"


# ---------------------------------------------------------------------------
# Iteration limit
# ---------------------------------------------------------------------------

class TestIterationLimit:
    def test_loop_guard_raises_runtime_error(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        block.tool_max_iterations = 2
        # All responses are tool calls — never returns text
        _patch_openai(
            monkeypatch,
            [_tool_call_response("add", {"a": 1, "b": 1})] * 10,
        )
        inputs = {block.input_nodes[0].node_id: [make_message("user", "go", "src")]}
        with pytest.raises(RuntimeError, match="Tool loop exceeded"):
            block.run(inputs)

    def test_zero_iterations_raises_on_first_tool_call(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        block.tool_max_iterations = 0
        _patch_openai(
            monkeypatch,
            [_tool_call_response("add", {"a": 1, "b": 1})] * 5,
        )
        inputs = {block.input_nodes[0].node_id: [make_message("user", "go", "src")]}
        with pytest.raises(RuntimeError, match="Tool loop exceeded"):
            block.run(inputs)

    def test_text_on_last_allowed_iteration_succeeds(self, block, monkeypatch):
        block.enabled_tools = ["add"]
        block.tool_max_iterations = 1
        # 1 tool call, then text — should succeed (1 iteration used, limit is 1)
        out = _run(
            block,
            monkeypatch,
            [
                _tool_call_response("add", {"a": 1, "b": 1}),
                _text_response("Done."),
            ],
        )
        msgs = out[block.output_nodes[0].node_id]
        assert msgs[-1].content == "Done."
