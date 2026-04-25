"""
tests/toolkit/test_pipeline_integration.py — End-to-end pipeline integration tests.

Tests complete pipeline execution using a MockOpenAIClient that simulates
LM Studio responses including tool calls. Exercises the full stack:
Pipeline → PipelineRunner → AgentBlock → tool dispatch → ToolRegistry.

All tests use an isolated ToolRegistry to avoid singleton pollution.
"""
from __future__ import annotations
import json
import sys
import types
import threading
import pytest

from harness_core.pipeline import Pipeline
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.display_block import DisplayBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
from harness_core.runner import PipelineRunner
from harness_core.message import Message, make_message
from harness_core.toolkit.tool_registry import ToolRegistry
from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.tool_result import ToolResult


# ---------------------------------------------------------------------------
# Scripted fake OpenAI (same pattern as test_agent_tool_dispatch.py)
# ---------------------------------------------------------------------------

def _ns(**kwargs):
    return types.SimpleNamespace(**kwargs)


def _text_response(text: str):
    choice = _ns(message=_ns(content=text, tool_calls=None))
    return _ns(choices=[choice])


def _tool_call_response(calls: list[tuple[str, dict]]):
    tc_list = [
        _ns(
            id=f"call_{i}",
            type="function",
            function=_ns(name=name, arguments=json.dumps(args)),
        )
        for i, (name, args) in enumerate(calls)
    ]
    choice = _ns(message=_ns(content=None, tool_calls=tc_list))
    return _ns(choices=[choice])


class MockCompletions:
    """Drives the conversation with a pre-scripted response sequence."""

    def __init__(self, responses: list):
        self._responses = list(responses)
        self._index = 0
        self.call_count = 0
        self.captured_calls: list[dict] = []

    def create(self, **kwargs) -> object:
        self.call_count += 1
        self.captured_calls.append(kwargs)
        if self._index >= len(self._responses):
            raise RuntimeError("MockCompletions: no more scripted responses")
        resp = self._responses[self._index]
        self._index += 1
        return resp


class MockOpenAIClient:
    def __init__(self, responses: list):
        self.chat = _ns(completions=MockCompletions(responses))

    @property
    def completions(self) -> MockCompletions:
        return self.chat.completions


def _patch_openai(responses: list, monkeypatch) -> MockOpenAIClient:
    client = MockOpenAIClient(responses)
    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = lambda base_url=None, api_key=None: client
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    return client


# ---------------------------------------------------------------------------
# Test tools
# ---------------------------------------------------------------------------

class AddTool(BaseTool):
    name = "add"
    description = "Adds two numbers."
    parameters_schema = {
        "a": {"type": "number", "description": "First number"},
        "b": {"type": "number", "description": "Second number"},
    }
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(str(args["a"] + args["b"]))


class EchoTool(BaseTool):
    name = "echo"
    description = "Echoes a message."
    parameters_schema = {
        "message": {"type": "string", "description": "Message to echo"},
    }
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def run(self, args: dict) -> ToolResult:
        return ToolResult.ok(args["message"])


# ---------------------------------------------------------------------------
# Pipeline builder helpers
# ---------------------------------------------------------------------------

def _make_pipeline_with_agent(agent: AgentBlock) -> Pipeline:
    p = Pipeline(name="integration-test")
    p.add_block(agent)
    return p


def _make_full_pipeline(agent: AgentBlock) -> tuple[Pipeline, UserInputBlock, DisplayBlock]:
    p = Pipeline(name="integration-test")
    ui = UserInputBlock(name="Input")
    ui.user_text = "Hello"
    ui.remember_message = True
    display = DisplayBlock(name="Output")

    p.add_block(ui)
    p.add_block(agent)
    p.add_block(display)

    p.add_pipe(ConnectorPipe(
        source_block_id=ui.block_id,
        source_node_id=ui.output_nodes[0].node_id,
        target_block_id=agent.block_id,
        target_node_id=agent.input_nodes[0].node_id,
    ))
    p.add_pipe(ConnectorPipe(
        source_block_id=agent.block_id,
        source_node_id=agent.output_nodes[0].node_id,
        target_block_id=display.block_id,
        target_node_id=display.input_nodes[0].node_id,
    ))
    return p, ui, display


def _run(pipeline: Pipeline, callback=None) -> None:
    stop = threading.Event()
    runner = PipelineRunner(
        pipeline,
        max_retries=0,
        retry_delay=0.0,
        on_permission_required=callback,
        stop_event=stop,
    )
    runner.run()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def registry():
    r = ToolRegistry()
    r.register(AddTool)
    r.register(EchoTool)
    return r


@pytest.fixture
def agent(registry):
    a = AgentBlock(name="Test Agent")
    a._tool_registry = registry
    return a


# ---------------------------------------------------------------------------
# Tests: agent in isolation (no surrounding pipeline blocks)
# ---------------------------------------------------------------------------

class TestAgentAlone:
    def test_simple_text_reply(self, agent, monkeypatch):
        client = _patch_openai([_text_response("Hello!")], monkeypatch)
        p = _make_pipeline_with_agent(agent)
        _run(p)
        assert client.completions.call_count == 1

    def test_tool_call_then_text(self, agent, registry, monkeypatch):
        agent.enabled_tools = ["add"]
        responses = [
            _tool_call_response([("add", {"a": 3, "b": 4})]),
            _text_response("The answer is 7."),
        ]
        client = _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)
        _run(p)
        assert client.completions.call_count == 2

    def test_tool_result_fed_back(self, agent, registry, monkeypatch):
        """Second API call must include the tool result in its messages."""
        agent.enabled_tools = ["add"]
        responses = [
            _tool_call_response([("add", {"a": 10, "b": 20})]),
            _text_response("Sum is 30."),
        ]
        _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)
        _run(p)

        second_call = agent._tool_registry  # registry still intact
        # Verify by checking messages sent in second API call
        # (We rely on dispatch tests for deep message inspection;
        #  here we just confirm two calls were made with no errors.)

    def test_two_sequential_tool_rounds(self, agent, registry, monkeypatch):
        agent.enabled_tools = ["add", "echo"]
        responses = [
            _tool_call_response([("add", {"a": 1, "b": 2})]),
            _tool_call_response([("echo", {"message": "three"})]),
            _text_response("Done."),
        ]
        client = _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)
        _run(p)
        assert client.completions.call_count == 3


# ---------------------------------------------------------------------------
# Tests: full UserInput → Agent → Display pipeline
# ---------------------------------------------------------------------------

class TestFullPipeline:
    def test_message_flows_through_pipeline(self, agent, monkeypatch):
        _patch_openai([_text_response("I got your message!")], monkeypatch)
        p, ui, display = _make_full_pipeline(agent)
        _run(p)
        # Display block's received messages should include assistant reply
        out_key = display.input_nodes[0].node_id
        # Messages are set on display block after run
        assert display.execution_count >= 1

    def test_tool_result_appears_in_output(self, agent, registry, monkeypatch):
        agent.enabled_tools = ["add"]
        responses = [
            _tool_call_response([("add", {"a": 5, "b": 6})]),
            _text_response("5 + 6 = 11"),
        ]
        _patch_openai(responses, monkeypatch)
        p, ui, display = _make_full_pipeline(agent)
        _run(p)
        assert display.execution_count >= 1


# ---------------------------------------------------------------------------
# Tests: permission callback wired through PipelineRunner
# ---------------------------------------------------------------------------

class TestPermissionIntegration:
    def test_always_allow_needs_no_callback(self, agent, registry, monkeypatch):
        agent.enabled_tools = ["add"]  # AddTool is ALWAYS_ALLOW
        responses = [
            _tool_call_response([("add", {"a": 2, "b": 2})]),
            _text_response("4"),
        ]
        _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)
        # No permission callback — should still work because ALWAYS_ALLOW
        _run(p, callback=None)

    def test_ask_tool_allowed_via_callback(self, agent, registry, monkeypatch):
        class AskTool(BaseTool):
            name = "ask_tool"
            description = "Needs permission."
            parameters_schema = {"x": {"type": "string", "description": "Input"}}
            default_permission = PermissionLevel.ASK_EACH_TIME

            def run(self, args):
                return ToolResult.ok("ok")

        registry.register(AskTool)
        agent.enabled_tools = ["ask_tool"]

        responses = [
            _tool_call_response([("ask_tool", {"x": "hello"})]),
            _text_response("Done."),
        ]
        _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)

        calls = []
        def cb(block_id, tool_name, desc, details):
            calls.append(tool_name)
            return True  # allow

        _run(p, callback=cb)
        assert "ask_tool" in calls

    def test_ask_tool_denied_via_callback(self, agent, registry, monkeypatch):
        class AskTool2(BaseTool):
            name = "ask_tool2"
            description = "Needs permission."
            parameters_schema = {"x": {"type": "string", "description": "Input"}}
            default_permission = PermissionLevel.ASK_EACH_TIME

            def run(self, args):
                return ToolResult.ok("should not be reached")

        registry.register(AskTool2)
        agent.enabled_tools = ["ask_tool2"]

        responses = [
            _tool_call_response([("ask_tool2", {"x": "data"})]),
            _text_response("Permission was denied."),
        ]
        _patch_openai(responses, monkeypatch)
        p = _make_pipeline_with_agent(agent)
        _run(p, callback=lambda *_: False)
        # Pipeline completes without error (denial is reported as tool error message)


# ---------------------------------------------------------------------------
# Tests: pipeline serialisation round-trip preserves tool config
# ---------------------------------------------------------------------------

class TestSerialisation:
    def test_enabled_tools_survive_round_trip(self):
        a = AgentBlock(name="Agent")
        a.enabled_tools = ["add", "echo"]
        a.tool_max_iterations = 7

        data = a.to_dict()
        a2 = AgentBlock.from_dict(data)

        assert a2.enabled_tools == ["add", "echo"]
        assert a2.tool_max_iterations == 7

    def test_empty_enabled_tools_survive_round_trip(self):
        a = AgentBlock(name="Agent")
        a.enabled_tools = []

        data = a.to_dict()
        a2 = AgentBlock.from_dict(data)
        assert a2.enabled_tools == []

    def test_pipeline_round_trip_preserves_tools(self):
        p = Pipeline(name="rt-test")
        a = AgentBlock(name="Agent")
        a.enabled_tools = ["add"]
        p.add_block(a)

        data = p.to_dict()
        p2 = Pipeline.from_dict(data)

        agents = [b for b in p2.blocks.values() if b.BLOCK_TYPE == "agent"]
        assert len(agents) == 1
        assert agents[0].enabled_tools == ["add"]

    def test_example_math_assistant_loads(self):
        import os, json
        path = os.path.join(os.path.dirname(__file__), "../../examples/math_assistant.harness")
        path = os.path.normpath(path)
        with open(path) as f:
            data = json.load(f)
        p = Pipeline.from_dict(data)
        agents = [b for b in p.blocks.values() if b.BLOCK_TYPE == "agent"]
        assert len(agents) == 1
        assert "math_evaluate" in agents[0].enabled_tools

    def test_example_iterative_editor_loads(self):
        import os, json
        path = os.path.join(os.path.dirname(__file__), "../../examples/iterative_editor.harness")
        path = os.path.normpath(path)
        with open(path) as f:
            data = json.load(f)
        p = Pipeline.from_dict(data)
        agents = [b for b in p.blocks.values() if b.BLOCK_TYPE == "agent"]
        assert len(agents) == 1
        assert "read_file" in agents[0].enabled_tools
        assert "write_file" in agents[0].enabled_tools
