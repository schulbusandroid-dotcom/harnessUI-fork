from __future__ import annotations
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node


class StopBlock(BaseBlock):
    """
    Immediately halts all pipeline activity when reached.
    Consumes its input and produces no output.
    The runner detects this block type and sets stop_event before
    continuing, so all subsequent blocks are skipped.
    """

    BLOCK_TYPE = "stop"

    def __init__(self, name: str = "", block_id: str | None = None):
        super().__init__(name=name or "Stop", block_id=block_id)
        self.input_nodes  = [make_node("in", "input")]
        self.output_nodes = []

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        return {}

    def _extra_to_dict(self) -> dict[str, Any]:
        return {}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        pass
