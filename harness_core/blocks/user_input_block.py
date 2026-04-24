"""
core/blocks/user_input_block.py — Block that injects user-supplied text.

This block is typically placed at the start of a pipeline.
It has one optional input node (for trigger-chaining) and one output
node that emits the user's text as a single Message.

If the trigger input carries messages (e.g. conversation history from an
upstream AgentBlock), those messages are forwarded and the new user
message is appended.  When placed at the start with no upstream connection
the output is simply the single user message, as before.
"""

from __future__ import annotations
from harness_core.message import Message, make_message, make_node
from .base_block import BaseBlock


class UserInputBlock(BaseBlock):
    BLOCK_TYPE = "user_input"

    def __init__(self, name: str = "User Input", block_id: str | None = None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [make_node("messages in", "input")]
        self.output_nodes = [make_node("text out", "output")]
        self.user_text: str = ""
        self.remember_message: bool = True

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        incoming = inputs.get(self.input_nodes[0].node_id, [])
        msg = make_message(role="user", content=self.user_text, source_block=self.block_id)
        return {self.output_nodes[0].node_id: incoming + [msg]}

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {"user_text": self.user_text, "remember_message": self.remember_message}

    def _extra_from_dict(self, data: dict) -> None:
        self.user_text = data.get("user_text", "")
        self.remember_message = data.get("remember_message", True)
