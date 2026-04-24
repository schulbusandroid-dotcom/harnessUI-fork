"""
core/blocks/display_block.py — Passthrough block that captures messages for display.

Receives messages on its single input node, stores them for the UI to read,
and forwards them unchanged to its single output node so the pipeline can
continue downstream.

Settings
--------
show_full_json : bool
    False (default) — display only the content of the last assistant message
                      (or last message of any role if no assistant message exists)
    True            — display the full JSON of every message in the list
"""

from __future__ import annotations
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node


class DisplayBlock(BaseBlock):
    BLOCK_TYPE = "display"

    def __init__(
        self,
        name: str = "",
        block_id: str | None = None,
        show_full_json: bool = False,
    ):
        super().__init__(name=name or "Display", block_id=block_id)
        self.show_full_json: bool = show_full_json
        self.last_received: list[Message] = []
        self.input_nodes  = [make_node("in", "input")]
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        messages: list[Message] = []
        for msg_list in inputs.values():
            messages.extend(msg_list)
        self.last_received = messages
        out_node_id = self.output_nodes[0].node_id
        return {out_node_id: messages}

    def _extra_to_dict(self) -> dict[str, Any]:
        return {"show_full_json": self.show_full_json}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        self.show_full_json = data.get("show_full_json", False)
        self.last_received  = []
