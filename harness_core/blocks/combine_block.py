"""
core/blocks/combine_block.py — Merges N inputs into one output.

Waits until all connected input nodes have received data, then
concatenates all message lists in node order and emits the result.
Input count is flexible.
"""

from __future__ import annotations
from harness_core.message import Message, Node, make_node
from .base_block import BaseBlock


class CombineBlock(BaseBlock):
    BLOCK_TYPE = "combine"

    def __init__(
        self,
        name: str = "Combine",
        num_inputs: int = 2,
        block_id: str | None = None,
    ):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [
            make_node(f"in {i + 1}", "input") for i in range(num_inputs)
        ]
        self.output_nodes = [make_node("combined out", "output")]

    # ------------------------------------------------------------------
    # Dynamic input management
    # ------------------------------------------------------------------

    def add_input(self) -> Node:
        """Add a new input node and return it."""
        n = make_node(f"in {len(self.input_nodes) + 1}", "input")
        self.input_nodes.append(n)
        return n

    def remove_input(self, node_id: str) -> bool:
        """Remove an input node by node_id. Returns True if found and removed."""
        before = len(self.input_nodes)
        self.input_nodes = [n for n in self.input_nodes if n.node_id != node_id]
        return len(self.input_nodes) < before

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        combined: list[Message] = []
        for node in self.input_nodes:
            combined.extend(inputs.get(node.node_id, []))
        return {self.output_nodes[0].node_id: combined}

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {}

    def _extra_from_dict(self, data: dict) -> None:
        pass
