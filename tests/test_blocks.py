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

    def _msgs(self, n=20):
        return [make_message("user", f"m{i}", "b") for i in range(n)]

    def test_defaults(self):
        b = AgentBlock()
        assert b.endpoint_url == "http://localhost:1234/v1"
        assert b.input_n == 0
        assert b.output_n == 0

    def test_trim_input_zero_means_all(self):
        b = AgentBlock()
        b.input_n = 0
        result = b._trim_input(self._msgs(20))
        assert len(result) == 20

    def test_trim_input_last_n(self):
        b = AgentBlock()
        b.input_n = 5
        result = b._trim_input(self._msgs(20))
        assert len(result) == 5
        assert result[0].content == "m15"

    def test_trim_output_zero_means_all(self):
        b = AgentBlock()
        b.output_n = 0
        result = b._trim_output(self._msgs(20))
        assert len(result) == 20

    def test_trim_output_last_n(self):
        b = AgentBlock()
        b.output_n = 3
        result = b._trim_output(self._msgs(20))
        assert len(result) == 3
        assert result[0].content == "m17"

    def test_serialise_round_trip(self):
        b = AgentBlock(name="My Agent")
        b.system_prompt = "Be concise."
        b.input_n = 4
        b.output_n = 2
        b.model_name = "llama-3"
        d = b.to_dict()
        b2 = AgentBlock.from_dict(d)
        assert b2.block_id == b.block_id
        assert b2.system_prompt == "Be concise."
        assert b2.input_n == 4
        assert b2.output_n == 2
        assert b2.model_name == "llama-3"

    def test_migrate_legacy_context_policy_last_n(self):
        """Old saves with context_policy='last_n' should map to input_n."""
        b = AgentBlock()
        b._extra_from_dict({"context_policy": "last_n", "context_n": 7})
        assert b.input_n == 7
        assert b.output_n == 0

    def test_migrate_legacy_context_policy_all(self):
        """Old saves with context_policy='all' should map to input_n=0."""
        b = AgentBlock()
        b._extra_from_dict({"context_policy": "all", "context_n": 10})
        assert b.input_n == 0


class TestAgentBlockRun:
    """Test AgentBlock.run() with a mocked OpenAI client."""

    def _make_block(self, input_n=0, output_n=0):
        b = AgentBlock()
        b.input_n = input_n
        b.output_n = output_n
        return b

    def _mock_openai(self, monkeypatch, reply="reply"):
        import types

        class FakeChoice:
            message = types.SimpleNamespace(content=reply)

        class FakeResponse:
            choices = [FakeChoice()]

        class FakeClient:
            def __init__(self, **kw): pass
            class chat:
                class completions:
                    @staticmethod
                    def create(**kw): return FakeResponse()

        monkeypatch.setattr("harness_core.blocks.agent_block.AgentBlock.run",
                            AgentBlock.run)
        import sys
        fake_openai = types.ModuleType("openai")
        fake_openai.OpenAI = FakeClient
        monkeypatch.setitem(sys.modules, "openai", fake_openai)
        return FakeClient

    def _run(self, b, msgs, monkeypatch):
        import types, sys
        reply_content = "reply"

        class FakeChoice:
            message = types.SimpleNamespace(content=reply_content)

        class FakeResponse:
            choices = [FakeChoice()]

        class FakeCompletions:
            def create(self, **kw):
                return FakeResponse()

        class FakeChat:
            completions = FakeCompletions()

        class FakeClient:
            def __init__(self, **kw): pass
            chat = FakeChat()

        fake_openai = types.ModuleType("openai")
        fake_openai.OpenAI = FakeClient
        monkeypatch.setitem(sys.modules, "openai", fake_openai)

        inputs = {b.input_nodes[0].node_id: msgs}
        return b.run(inputs)

    def _msgs(self, n):
        return [make_message("user", f"m{i}", "src") for i in range(n)]

    def test_no_limits_all_pass_through(self, monkeypatch):
        b = self._make_block(input_n=0, output_n=0)
        msgs = self._msgs(5)
        out = self._run(b, msgs, monkeypatch)
        result = out[b.output_nodes[0].node_id]
        # all 5 originals + 1 reply
        assert len(result) == 6
        assert result[-1].role == "assistant"

    def test_input_limited(self, monkeypatch):
        """LLM receives only last 2 messages, but full list + reply is emitted."""
        b = self._make_block(input_n=2, output_n=0)
        msgs = self._msgs(5)
        out = self._run(b, msgs, monkeypatch)
        result = out[b.output_nodes[0].node_id]
        assert len(result) == 6  # 5 originals + reply

    def test_output_limited(self, monkeypatch):
        """Only the last 1 message (the reply) is emitted downstream."""
        b = self._make_block(input_n=0, output_n=1)
        msgs = self._msgs(5)
        out = self._run(b, msgs, monkeypatch)
        result = out[b.output_nodes[0].node_id]
        assert len(result) == 1
        assert result[0].role == "assistant"

    def test_both_limited(self, monkeypatch):
        """input trimmed to 2 for LLM, output trimmed to 1 downstream."""
        b = self._make_block(input_n=2, output_n=1)
        msgs = self._msgs(5)
        out = self._run(b, msgs, monkeypatch)
        result = out[b.output_nodes[0].node_id]
        assert len(result) == 1
        assert result[0].role == "assistant"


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
