"""
core/blocks/base_block.py — Abstract base class for all block types.

Every block in a pipeline inherits from BaseBlock.
Defines the common interface: unique ID, type name, typed Node lists,
and serialisation (to_dict / from_dict) so pipelines can be saved to JSON.

Node ownership
--------------
Each block owns two lists of Node objects:
    input_nodes  — where data arrives from upstream pipes
    output_nodes — where data leaves toward downstream pipes

Subclasses populate these lists in their __init__ using make_node().
"""

from __future__ import annotations
import uuid
from abc import ABC, abstractmethod
from typing import Any

from harness_core.message import Node, Message, make_node  # re-export make_node for subclasses


class BaseBlock(ABC):
    """
    Abstract base for every pipeline block.

    Subclasses must implement:
        BLOCK_TYPE             class-level string constant
        run(inputs)            execution logic
        _extra_to_dict()       return a dict of type-specific fields to save
        _extra_from_dict(data) restore type-specific fields from a saved dict
    """

    BLOCK_TYPE: str = "base"   # overridden in each subclass

    def __init__(self, name: str = "", block_id: str | None = None):
        self.block_id: str = block_id or str(uuid.uuid4())
        self.name: str = name or self.BLOCK_TYPE
        self.input_nodes: list[Node] = []
        self.output_nodes: list[Node] = []
        # Canvas position — stored here so the UI can persist it
        self.canvas_x: float = 0.0
        self.canvas_y: float = 0.0
        # Cumulative count of successful executions for this block instance
        self.execution_count: int = 0

    # ------------------------------------------------------------------
    # Node lookup helpers
    # ------------------------------------------------------------------

    def get_node(self, node_id: str) -> Node | None:
        """Find a node by ID across both input and output lists."""
        for node in self.input_nodes + self.output_nodes:
            if node.node_id == node_id:
                return node
        return None

    def input_node_ids(self) -> list[str]:
        return [n.node_id for n in self.input_nodes]

    def output_node_ids(self) -> list[str]:
        return [n.node_id for n in self.output_nodes]

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    @abstractmethod
    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        """
        Execute the block.

        Parameters
        ----------
        inputs : dict mapping node_id -> list[Message]
            One entry per connected input node.

        Returns
        -------
        dict mapping node_id -> list[Message]
            One entry per output node that produces data.
        """

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Serialise the block to a JSON-safe dict."""
        return {
            "block_id": self.block_id,
            "block_type": self.BLOCK_TYPE,
            "name": self.name,
            "canvas_x": self.canvas_x,
            "canvas_y": self.canvas_y,
            "execution_count": self.execution_count,
            "input_nodes": [n.to_dict() for n in self.input_nodes],
            "output_nodes": [n.to_dict() for n in self.output_nodes],
            **self._extra_to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BaseBlock":
        """
        Reconstruct a block from a saved dict.
        Called by the block registry — not directly by user code.
        """
        instance = cls.__new__(cls)
        instance.block_id = data["block_id"]
        instance.name = data["name"]
        instance.canvas_x = data.get("canvas_x", 0.0)
        instance.canvas_y = data.get("canvas_y", 0.0)
        instance.execution_count = data.get("execution_count", 0)
        instance.input_nodes = [Node.from_dict(n) for n in data.get("input_nodes", [])]
        instance.output_nodes = [Node.from_dict(n) for n in data.get("output_nodes", [])]
        instance._extra_from_dict(data)
        return instance

    def _extra_to_dict(self) -> dict[str, Any]:
        """Override in subclasses to add type-specific fields to the saved dict."""
        return {}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        """Override in subclasses to restore type-specific fields from a saved dict."""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return f"<{self.BLOCK_TYPE} id={self.block_id[:8]} name={self.name!r}>"
