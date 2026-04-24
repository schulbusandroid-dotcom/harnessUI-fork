from __future__ import annotations
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node


class StartBlock(BaseBlock):
    """
    Entry point block. Emits no messages — the runner executes all blocks in
    topological order unconditionally, so no trigger signal is needed.
    Multiple StartBlocks may exist in one pipeline.
    """

    BLOCK_TYPE = "start"

    def __init__(self, name: str = "", block_id: str | None = None):
        super().__init__(name=name or "Start", block_id=block_id)
        self.input_nodes  = []
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        return {self.output_nodes[0].node_id: []}

    def _extra_to_dict(self) -> dict[str, Any]:
        return {}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        pass
