"""
core/blocks/splitter_block.py — Duplicates one input to N outputs.

Takes the message list arriving on its single input node and sends an
identical deep-copy to each output node. Output count is flexible.
"""

from __future__ import annotations
import copy
from harness_core.message import Message, Node, make_node
from .base_block import BaseBlock


class SplitterBlock(BaseBlock):
    BLOCK_TYPE = "splitter"

    def __init__(
        self,
        name: str = "Splitter",
        num_outputs: int = 2,
        block_id: str | None = None,
    ):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [make_node("in", "input")]
        self.output_nodes = [
            make_node(f"out {i + 1}", "output") for i in range(num_outputs)
        ]

    # ------------------------------------------------------------------
    # Dynamic output management
    # ------------------------------------------------------------------

    def add_output(self) -> Node:
        """Add a new output node and return it."""
        n = make_node(f"out {len(self.output_nodes) + 1}", "output")
        self.output_nodes.append(n)
        return n

    def remove_output(self, node_id: str) -> bool:
        """Remove an output node by node_id. Returns True if found and removed."""
        before = len(self.output_nodes)
        self.output_nodes = [n for n in self.output_nodes if n.node_id != node_id]
        return len(self.output_nodes) < before

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        messages = inputs.get(self.input_nodes[0].node_id, [])
        return {
            out.node_id: copy.deepcopy(messages)
            for out in self.output_nodes
        }

    # ------------------------------------------------------------------
    # Serialisation extras  (node lists saved by BaseBlock)
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {}

    def _extra_from_dict(self, data: dict) -> None:
        pass
