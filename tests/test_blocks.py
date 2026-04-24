"""
tests/test_blocks.py — Unit tests for all block types.
"""

import pytest
from harness_core.message import make_message, Message
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.connector_pipe import ConnectorPipe


class TestUserInputBlock:
    def test_run_produces_user_message(self):
        b = UserInputBlock()
        b.user_text = "Hello world"
        out = b.run({})
        node_id = b.output_nodes[0].node_id
        assert node_id in out
        msgs = out[node_id]
        assert len(msgs) == 1
        assert msgs[0].role == "user"
        assert msgs[0].content == "Hello world"

    def test_empty_text(self):
        b = UserInputBlock()
        b.user_text = ""
        out = b.run({})
        msgs = out[b.output_nodes[0].node_id]
        assert msgs[0].content == ""

    def test_serialise_round_trip(self):
        b = UserInputBlock(name="My Input")
        b.user_text = "Test text"
        d = b.to_dict()
        b2 = UserInputBlock.from_dict(d)
        assert b2.block_id == b.block_id
        assert b2.user_text == "Test text"
        assert len(b2.output_nodes) == 1

    def test_block_type(self):
        assert UserInputBlock.BLOCK_TYPE == "user_input"


class TestSplitterBlock:
    def _make_msgs(self, n=2) -> list[Message]:
        return [make_message("user", f"msg {i}", "src") for i in range(n)]

    def test_duplicates_to_all_outputs(self):
        b = SplitterBlock(num_outputs=3)
        msgs = self._make_msgs(2)
        inputs = {b.input_nodes[0].node_id: msgs}
        out = b.run(inputs)
        assert len(out) == 3
        for node_id, result in out.items():
            assert len(result) == 2
            assert result[0].content == "msg 0"

    def test_deep_copy_isolation(self):
        b = SplitterBlock(num_outputs=2)
        msgs = self._make_msgs(1)
        inputs = {b.input_nodes[0].node_id: msgs}
        out = b.run(inputs)
        ids = list(out.keys())
        # Mutating one branch should not affect the other
        out[ids[0]][0].content = "modified"
        assert out[ids[1]][0].content == "msg 0"

    def test_add_output(self):
        b = SplitterBlock(num_outputs=2)
        n = b.add_output()
        assert len(b.output_nodes) == 3
        assert n.kind == "output"

    def test_remove_output(self):
        b = SplitterBlock(num_outputs=3)
        node_id = b.output_nodes[1].node_id
        result = b.remove_output(node_id)
        assert result is True
        assert len(b.output_nodes) == 2

    def test_remove_nonexistent_output(self):
        b = SplitterBlock(num_outputs=2)
        assert b.remove_output("nonexistent-id") is False

    def test_serialise_round_trip(self):
        b = SplitterBlock(num_outputs=4)
        d = b.to_dict()
        b2 = SplitterBlock.from_dict(d)
        assert b2.block_id == b.block_id
        assert len(b2.output_nodes) == 4


class TestCombineBlock:
    def _make_msgs(self, role, texts) -> list[Message]:
        return [make_message(role, t, "src") for t in texts]

    def test_combines_in_order(self):
        b = CombineBlock(num_inputs=2)
        msgs_a = self._make_msgs("user", ["A1", "A2"])
        msgs_b = self._make_msgs("assistant", ["B1"])
        inputs = {
            b.input_nodes[0].node_id: msgs_a,
            b.input_nodes[1].node_id: msgs_b,
        }
        out = b.run(inputs)
        result = out[b.output_nodes[0].node_id]
        assert len(result) == 3
        assert result[0].content == "A1"
        assert result[2].content == "B1"

    def test_missing_input_is_empty(self):
        b = CombineBlock(num_inputs=2)
        # Only feed one input — the other should default to []
        inputs = {b.input_nodes[0].node_id: self._make_msgs("user", ["X"])}
        out = b.run(inputs)
        result = out[b.output_nodes[0].node_id]
        assert len(result) == 1

    def test_add_input(self):
        b = CombineBlock(num_inputs=2)
        n = b.add_input()
        assert len(b.input_nodes) == 3
        assert n.kind == "input"

    def test_remove_input(self):
        b = CombineBlock(num_inputs=3)
        node_id = b.input_nodes[0].node_id
        result = b.remove_input(node_id)
        assert result is True
        assert len(b.input_nodes) == 2

    def test_serialise_round_trip(self):
        b = CombineBlock(num_inputs=3, name="My Combiner")
        d = b.to_dict()
        b2 = CombineBlock.from_dict(d)
        assert b2.block_id == b.block_id
        assert len(b2.input_nodes) == 3


class TestAgentBlockConfig:
    """Test AgentBlock configuration and serialisation — no API call needed."""

    def test_defaults(self):
        b = AgentBlock()
        assert b.endpoint_url == "http://localhost:1234/v1"
        assert b.context_policy == "all"
        assert b.context_n == 10

    def test_context_policy_all(self):
        b = AgentBlock()
        b.context_policy = "all"
        msgs = [make_message("user", f"m{i}", "b") for i in range(20)]
        result = b._apply_context_policy(msgs)
        assert len(result) == 20

    def test_context_policy_last_n(self):
        b = AgentBlock()
        b.context_policy = "last_n"
        b.context_n = 5
        msgs = [make_message("user", f"m{i}", "b") for i in range(20)]
        result = b._apply_context_policy(msgs)
        assert len(result) == 5
        assert result[0].content == "m15"

    def test_serialise_round_trip(self):
        b = AgentBlock(name="My Agent")
        b.system_prompt = "Be concise."
        b.context_policy = "last_n"
        b.context_n = 7
        b.model_name = "llama-3"
        d = b.to_dict()
        b2 = AgentBlock.from_dict(d)
        assert b2.block_id == b.block_id
        assert b2.system_prompt == "Be concise."
        assert b2.context_policy == "last_n"
        assert b2.context_n == 7
        assert b2.model_name == "llama-3"


class TestConnectorPipe:
    def test_creation(self):
        p = ConnectorPipe("src-block", "src-node", "tgt-block", "tgt-node")
        assert p.source_block_id == "src-block"
        assert p.target_block_id == "tgt-block"
        assert p.messages == []

    def test_serialise_round_trip(self):
        p = ConnectorPipe("b1", "n1", "b2", "n2")
        d = p.to_dict()
        p2 = ConnectorPipe.from_dict(d)
        assert p2.pipe_id == p.pipe_id
        assert p2.source_block_id == "b1"
        assert p2.target_block_id == "b2"

    def test_clear(self):
        p = ConnectorPipe("b1", "n1", "b2", "n2")
        p.messages = [make_message("user", "hi", "b1")]
        p.clear()
        assert p.messages == []
