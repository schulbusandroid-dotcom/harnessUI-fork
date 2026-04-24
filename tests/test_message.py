"""
tests/test_message.py — Unit tests for Message and Node dataclasses.
"""

import pytest
from harness_core.message import (
    Message, Node, make_message, make_node,
    messages_to_api, messages_to_dicts, messages_from_dicts,
)


class TestMessage:
    def test_basic_creation(self):
        m = Message(role="user", content="Hello")
        assert m.role == "user"
        assert m.content == "Hello"
        assert m.message_id  # auto-generated
        assert m.timestamp

    def test_invalid_role_raises(self):
        with pytest.raises(ValueError, match="Invalid role"):
            Message(role="robot", content="Hi")

    def test_non_string_content_raises(self):
        with pytest.raises(TypeError):
            Message(role="user", content=123)

    def test_to_dict_round_trip(self):
        m = Message(role="assistant", content="World", source_block="block-1", tags=["important"])
        d = m.to_dict()
        m2 = Message.from_dict(d)
        assert m2.role == m.role
        assert m2.content == m.content
        assert m2.source_block == m.source_block
        assert m2.tags == m.tags
        assert m2.message_id == m.message_id

    def test_to_api_dict(self):
        m = Message(role="user", content="ping", source_block="b1", tags=["x"])
        api = m.to_api_dict()
        assert api == {"role": "user", "content": "ping"}
        # API dict must NOT contain internal metadata
        assert "source_block" not in api
        assert "tags" not in api
        assert "message_id" not in api

    def test_with_tag(self):
        m = Message(role="user", content="hi")
        m2 = m.with_tag("urgent")
        assert "urgent" in m2.tags
        assert "urgent" not in m.tags  # original unchanged

    def test_with_tag_no_duplicates(self):
        m = Message(role="user", content="hi", tags=["a"])
        m2 = m.with_tag("a")
        assert m2.tags.count("a") == 1

    def test_make_message_helper(self):
        m = make_message("system", "You are helpful.", "block-xyz")
        assert m.role == "system"
        assert m.source_block == "block-xyz"

    def test_messages_to_api(self):
        msgs = [
            Message(role="user", content="Hello"),
            Message(role="assistant", content="Hi"),
        ]
        api = messages_to_api(msgs)
        assert api == [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi"},
        ]

    def test_messages_round_trip(self):
        msgs = [
            make_message("user", "one", "b1"),
            make_message("assistant", "two", "b2"),
        ]
        dicts = messages_to_dicts(msgs)
        restored = messages_from_dicts(dicts)
        assert len(restored) == 2
        assert restored[0].content == "one"
        assert restored[1].role == "assistant"

    def test_all_valid_roles(self):
        for role in ("user", "assistant", "system"):
            m = Message(role=role, content="ok")
            assert m.role == role


class TestNode:
    def test_basic_creation(self):
        n = Node(label="input port", kind="input")
        assert n.label == "input port"
        assert n.kind == "input"
        assert n.multi is False
        assert n.node_id

    def test_invalid_kind_raises(self):
        with pytest.raises(ValueError, match="Invalid node kind"):
            Node(label="bad", kind="sideways")

    def test_to_dict_round_trip(self):
        n = Node(label="out 1", kind="output", multi=True)
        d = n.to_dict()
        n2 = Node.from_dict(d)
        assert n2.label == n.label
        assert n2.kind == n.kind
        assert n2.multi == n.multi
        assert n2.node_id == n.node_id

    def test_make_node_helper(self):
        n = make_node("messages in", "input", multi=False)
        assert n.kind == "input"
        assert n.label == "messages in"

    def test_unique_ids(self):
        n1 = make_node("a", "input")
        n2 = make_node("b", "input")
        assert n1.node_id != n2.node_id
