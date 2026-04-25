"""
tests/toolkit/test_runner_permission.py — Tests for on_permission_required wiring.

Verifies that PipelineRunner accepts and stores the permission callback, and
that it is injected onto AgentBlock instances (with enabled_tools) just before
run() is called.

AgentBlock.enabled_tools and the full dispatch loop are implemented in Phase 6.
These tests cover only the runner-level wiring introduced in Phase 4.
"""

import threading
import pytest

from harness_core.runner import PipelineRunner, PermissionRequiredCallback
from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock
from harness_core.blocks.agent_block import AgentBlock
from harness_core.message import Message, make_node


# ---------------------------------------------------------------------------
# Minimal blocks for testing
# ---------------------------------------------------------------------------

class PassthroughBlock(BaseBlock):
    """A block that passes its input through unchanged — used to build minimal pipelines."""
    BLOCK_TYPE = "passthrough"

    def __init__(self, name: str = "Pass"):
        super().__init__(name=name)
        self.input_nodes  = [make_node("in",  "input")]
        self.output_nodes = [make_node("out", "output")]
        self.received_permission_callback = None

    def run(self, inputs: dict) -> dict:
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        return {self.output_nodes[0].node_id: msgs}


class CallbackCapturingAgentBlock(AgentBlock):
    """AgentBlock subclass that records the injected callback and returns immediately."""

    def run(self, inputs: dict) -> dict:
        # Capture whatever the runner injected before calling run()
        self.received_permission_callback = getattr(self, "_on_permission_required", None)
        # Return empty output without hitting the network
        return {self.output_nodes[0].node_id: []}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_single_block_pipeline(block: BaseBlock) -> Pipeline:
    p = Pipeline(name="test")
    p.add_block(block)
    return p


def _make_runner(pipeline: Pipeline, callback=None) -> PipelineRunner:
    return PipelineRunner(
        pipeline,
        max_retries=0,
        retry_delay=0.0,
        on_permission_required=callback,
        stop_event=threading.Event(),
    )


# ---------------------------------------------------------------------------
# PermissionRequiredCallback type alias
# ---------------------------------------------------------------------------

class TestCallbackTypeAlias:
    def test_type_alias_exists(self):
        from harness_core.runner import PermissionRequiredCallback
        assert PermissionRequiredCallback is not None

    def test_none_is_accepted(self):
        block = PassthroughBlock()
        runner = _make_runner(_make_single_block_pipeline(block), callback=None)
        assert runner.on_permission_required is None

    def test_callable_is_stored(self):
        calls = []
        def cb(block_id, tool_name, desc, details):
            calls.append((block_id, tool_name))
            return True

        block = PassthroughBlock()
        runner = _make_runner(_make_single_block_pipeline(block), callback=cb)
        assert runner.on_permission_required is cb


# ---------------------------------------------------------------------------
# Injection into AgentBlock before run()
# ---------------------------------------------------------------------------

class TestCallbackInjection:
    def test_callback_injected_when_enabled_tools_set(self):
        cb = lambda bid, name, desc, det: True
        block = CallbackCapturingAgentBlock(name="Agent")
        block.enabled_tools = ["math_evaluate"]

        runner = _make_runner(_make_single_block_pipeline(block), callback=cb)
        runner.run()

        assert block.received_permission_callback is cb

    def test_callback_not_injected_when_no_enabled_tools(self):
        cb = lambda bid, name, desc, det: True
        block = CallbackCapturingAgentBlock(name="Agent")
        block.enabled_tools = []   # no tools — injection should be skipped

        runner = _make_runner(_make_single_block_pipeline(block), callback=cb)
        runner.run()

        # _on_permission_required attribute should not have been set by the runner
        assert block.received_permission_callback is None

    def test_none_callback_injected_when_runner_has_none(self):
        block = CallbackCapturingAgentBlock(name="Agent")
        block.enabled_tools = ["math_evaluate"]

        runner = _make_runner(_make_single_block_pipeline(block), callback=None)
        runner.run()

        # Runner injects whatever it has — None is valid, agent will handle it
        assert block.received_permission_callback is None

    def test_non_agent_blocks_unaffected(self):
        cb = lambda bid, name, desc, det: True
        block = PassthroughBlock()

        runner = _make_runner(_make_single_block_pipeline(block), callback=cb)
        runner.run()

        # PassthroughBlock should not have had _on_permission_required set
        assert not hasattr(block, "_on_permission_required")
