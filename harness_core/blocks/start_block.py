from __future__ import annotations
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node


class StartBlock(BaseBlock):
    """
    Emits a single trigger Message when the pipeline starts.
    Has no inputs; its output impulse initiates downstream blocks.
    Multiple StartBlocks may exist in one pipeline.
    """

    BLOCK_TYPE = "start"

    def __init__(self, name: str = "", block_id: str | None = None):
        super().__init__(name=name or "Start", block_id=block_id)
        self.input_nodes  = []
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        trigger = Message(
            role="system",
            content="",
            source_block=self.block_id,
            tags=["trigger"],
        )
        return {self.output_nodes[0].node_id: [trigger]}

    def _extra_to_dict(self) -> dict[str, Any]:
        return {}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        pass
