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
persist_history : bool
    True (default) — accumulate all received batches in message_history
    False           — only keep last_received; discard older batches
max_history_size : int
    Maximum number of batches to retain (FIFO; oldest dropped first). Default 100.
"""

from __future__ import annotations
from datetime import datetime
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
        persist_history: bool = True,
        max_history_size: int = 100,
    ):
        super().__init__(name=name or "Display", block_id=block_id)
        self.show_full_json: bool = show_full_json
        self.persist_history: bool = persist_history
        self.max_history_size: int = max(1, max_history_size)
        self.last_received: list[Message] = []
        # Each entry: (received_at, messages)
        self.message_history: list[tuple[datetime, list[Message]]] = []
        self.input_nodes  = [make_node("in", "input")]
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        messages: list[Message] = []
        for msg_list in inputs.values():
            messages.extend(msg_list)
        self.last_received = messages
        if self.persist_history:
            self.message_history.append((datetime.now(), list(messages)))
            if len(self.message_history) > self.max_history_size:
                self.message_history = self.message_history[-self.max_history_size:]
        out_node_id = self.output_nodes[0].node_id
        return {out_node_id: messages}

    # ------------------------------------------------------------------
    # History API
    # ------------------------------------------------------------------

    def get_message_history(self) -> list[tuple[datetime, list[Message]]]:
        """Return all accumulated (timestamp, messages) batches."""
        return self.message_history

    def clear_message_history(self) -> None:
        self.message_history = []

    def get_history_size(self) -> int:
        return len(self.message_history)

    def set_max_history_size(self, size: int) -> None:
        self.max_history_size = max(1, size)
        if len(self.message_history) > self.max_history_size:
            self.message_history = self.message_history[-self.max_history_size:]

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict[str, Any]:
        return {
            "show_full_json":   self.show_full_json,
            "persist_history":  self.persist_history,
            "max_history_size": self.max_history_size,
        }

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        self.show_full_json   = data.get("show_full_json", False)
        self.persist_history  = data.get("persist_history", True)
        self.max_history_size = max(1, data.get("max_history_size", 100))
        self.last_received    = []
        self.message_history  = []
