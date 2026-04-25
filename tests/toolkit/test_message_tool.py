"""
tests/toolkit/test_message_tool.py — Tests for tool-calling extensions to Message.

Covers the three new message shapes required by the OpenAI tool-calling protocol:
  1. assistant message with tool_calls (LLM requesting a tool)
  2. tool-result message (role="tool", carries the tool's output back)
  3. regression: plain messages are fully unchanged
"""

import pytest
from harness_core.message import Message, messages_to_api, VALID_ROLES


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

SAMPLE_TOOL_CALLS = [
    {
        "id": "call_abc123",
        "type": "function",
        "function": {
            "name": "math_evaluate",
            "arguments": '{"expression": "2 + 2"}',
        },
    }
]

SAMPLE_TOOL_CALL_ID = "call_abc123"


# ---------------------------------------------------------------------------
# VALID_ROLES
# ---------------------------------------------------------------------------

class TestValidRoles:
    def test_tool_role_in_valid_roles(self):
        assert "tool" in VALID_ROLES

    def test_original_roles_still_valid(self):
        for role in ("user", "assistant", "system"):
            assert role in VALID_ROLES


# ---------------------------------------------------------------------------
# Construction — role="tool"
# ---------------------------------------------------------------------------

class TestToolRoleConstruction:
    def test_tool_role_valid_with_tool_call_id(self):
        msg = Message(role="tool", content="4", tool_call_id=SAMPLE_TOOL_CALL_ID)
        assert msg.role == "tool"
        assert msg.tool_call_id == SAMPLE_TOOL_CALL_ID

    def test_tool_role_without_tool_call_id_raises(self):
        with pytest.raises(ValueError, match="tool_call_id"):
            Message(role="tool", content="4")

    def test_tool_role_with_empty_tool_call_id_raises(self):
        with pytest.raises(ValueError, match="tool_call_id"):
            Message(role="tool", content="4", tool_call_id="")

    def test_tool_role_tool_calls_must_be_none(self):
        # tool_calls is for assistant messages, not tool-result messages
        with pytest.raises(ValueError, match="role='assistant'"):
            Message(
                role="tool",
                content="result",
                tool_call_id=SAMPLE_TOOL_CALL_ID,
                tool_calls=SAMPLE_TOOL_CALLS,
            )


# ---------------------------------------------------------------------------
# Construction — assistant with tool_calls
# ---------------------------------------------------------------------------

class TestAssistantToolCallsConstruction:
    def test_assistant_with_tool_calls_valid(self):
        msg = Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS)
        assert msg.tool_calls == SAMPLE_TOOL_CALLS

    def test_tool_calls_on_user_raises(self):
        with pytest.raises(ValueError, match="role='assistant'"):
            Message(role="user", content="hi", tool_calls=SAMPLE_TOOL_CALLS)

    def test_tool_calls_on_system_raises(self):
        with pytest.raises(ValueError, match="role='assistant'"):
            Message(role="system", content="sys", tool_calls=SAMPLE_TOOL_CALLS)

    def test_tool_calls_none_by_default(self):
        msg = Message(role="assistant", content="hello")
        assert msg.tool_calls is None

    def test_tool_call_id_none_by_default(self):
        msg = Message(role="user", content="hello")
        assert msg.tool_call_id is None


# ---------------------------------------------------------------------------
# to_api_dict — tool result
# ---------------------------------------------------------------------------

class TestToApiDictToolResult:
    def test_tool_result_has_tool_call_id(self):
        msg = Message(role="tool", content="4", tool_call_id=SAMPLE_TOOL_CALL_ID)
        d = msg.to_api_dict()
        assert d["role"] == "tool"
        assert d["tool_call_id"] == SAMPLE_TOOL_CALL_ID
        assert d["content"] == "4"

    def test_tool_result_no_extra_keys(self):
        msg = Message(role="tool", content="ok", tool_call_id=SAMPLE_TOOL_CALL_ID)
        d = msg.to_api_dict()
        assert set(d.keys()) == {"role", "tool_call_id", "content"}


# ---------------------------------------------------------------------------
# to_api_dict — assistant with tool_calls
# ---------------------------------------------------------------------------

class TestToApiDictAssistantToolCalls:
    def test_includes_tool_calls(self):
        msg = Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS)
        d = msg.to_api_dict()
        assert d["role"] == "assistant"
        assert d["tool_calls"] == SAMPLE_TOOL_CALLS

    def test_empty_content_serialised_as_none(self):
        msg = Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS)
        d = msg.to_api_dict()
        assert d["content"] is None

    def test_non_empty_content_preserved(self):
        # Some models return text alongside tool calls
        msg = Message(role="assistant", content="Let me look that up.", tool_calls=SAMPLE_TOOL_CALLS)
        d = msg.to_api_dict()
        assert d["content"] == "Let me look that up."

    def test_tool_calls_structure_intact(self):
        msg = Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS)
        d = msg.to_api_dict()
        call = d["tool_calls"][0]
        assert call["id"] == "call_abc123"
        assert call["function"]["name"] == "math_evaluate"


# ---------------------------------------------------------------------------
# to_api_dict — plain messages (regression)
# ---------------------------------------------------------------------------

class TestToApiDictRegression:
    def test_plain_user_message(self):
        msg = Message(role="user", content="Hello")
        d = msg.to_api_dict()
        assert d == {"role": "user", "content": "Hello"}

    def test_plain_assistant_message(self):
        msg = Message(role="assistant", content="Hi there")
        d = msg.to_api_dict()
        assert d == {"role": "assistant", "content": "Hi there"}

    def test_plain_system_message(self):
        msg = Message(role="system", content="You are helpful.")
        d = msg.to_api_dict()
        assert d == {"role": "system", "content": "You are helpful."}

    def test_no_tool_call_id_in_plain(self):
        msg = Message(role="user", content="hi")
        assert "tool_call_id" not in msg.to_api_dict()

    def test_no_tool_calls_in_plain(self):
        msg = Message(role="assistant", content="done")
        assert "tool_calls" not in msg.to_api_dict()


# ---------------------------------------------------------------------------
# to_dict / from_dict round-trip
# ---------------------------------------------------------------------------

class TestSerialisation:
    def test_tool_result_round_trip(self):
        original = Message(
            role="tool",
            content="The result is 4",
            source_block="block-1",
            tool_call_id=SAMPLE_TOOL_CALL_ID,
        )
        restored = Message.from_dict(original.to_dict())
        assert restored.role == "tool"
        assert restored.content == "The result is 4"
        assert restored.tool_call_id == SAMPLE_TOOL_CALL_ID
        assert restored.source_block == "block-1"

    def test_assistant_tool_calls_round_trip(self):
        original = Message(
            role="assistant",
            content="",
            source_block="agent-1",
            tool_calls=SAMPLE_TOOL_CALLS,
        )
        restored = Message.from_dict(original.to_dict())
        assert restored.role == "assistant"
        assert restored.tool_calls == SAMPLE_TOOL_CALLS
        assert restored.tool_call_id is None

    def test_plain_message_round_trip_unchanged(self):
        original = Message(role="user", content="hello", source_block="src")
        d = original.to_dict()
        assert "tool_calls" not in d
        assert "tool_call_id" not in d
        restored = Message.from_dict(d)
        assert restored.tool_calls is None
        assert restored.tool_call_id is None

    def test_tool_call_id_absent_in_plain_dict(self):
        msg = Message(role="assistant", content="answer")
        d = msg.to_dict()
        assert "tool_call_id" not in d

    def test_tool_calls_absent_in_plain_dict(self):
        msg = Message(role="user", content="question")
        d = msg.to_dict()
        assert "tool_calls" not in d


# ---------------------------------------------------------------------------
# messages_to_api (list helper)
# ---------------------------------------------------------------------------

class TestMessagesToApiWithTools:
    def test_mixed_sequence(self):
        msgs = [
            Message(role="user", content="What is 2+2?"),
            Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS),
            Message(role="tool", content="4", tool_call_id=SAMPLE_TOOL_CALL_ID),
            Message(role="assistant", content="The answer is 4."),
        ]
        api = messages_to_api(msgs)
        assert api[0] == {"role": "user", "content": "What is 2+2?"}
        assert api[1]["role"] == "assistant"
        assert api[1]["tool_calls"] == SAMPLE_TOOL_CALLS
        assert api[2]["role"] == "tool"
        assert api[2]["tool_call_id"] == SAMPLE_TOOL_CALL_ID
        assert api[3] == {"role": "assistant", "content": "The answer is 4."}


# ---------------------------------------------------------------------------
# __repr__
# ---------------------------------------------------------------------------

class TestRepr:
    def test_repr_tool_result(self):
        msg = Message(role="tool", content="42", tool_call_id="call_xyz")
        r = repr(msg)
        assert "tool" in r
        assert "call_xyz" in r

    def test_repr_assistant_tool_calls(self):
        msg = Message(role="assistant", content="", tool_calls=SAMPLE_TOOL_CALLS)
        r = repr(msg)
        assert "tool_calls" in r
        assert "math_evaluate" in r

    def test_repr_plain_unchanged(self):
        msg = Message(role="user", content="hello world")
        r = repr(msg)
        assert "user" in r
        assert "hello world" in r
