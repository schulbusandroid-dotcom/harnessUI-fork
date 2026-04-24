"""
core/blocks/connector_pipe.py — The wire between two nodes.

A ConnectorPipe links one output node on one block to one input node
on another block. At runtime it carries a list of Message objects from
the source block to the destination block.

Message and make_message are imported from harness_core.message and re-exported
here for convenience — other modules can import from either place.
"""

from __future__ import annotations
import uuid
from typing import Any

# Re-export the canonical types from harness_core.message
from harness_core.message import Message, make_message, messages_to_dicts, messages_from_dicts


class ConnectorPipe:
    """
    A directed connection between one output node and one input node.

    Attributes
    ----------
    pipe_id         : unique identifier
    source_block_id : block_id of the upstream block
    source_node_id  : node_id of the output node on that block
    target_block_id : block_id of the downstream block
    target_node_id  : node_id of the input node on that block
    messages        : data travelling through this pipe (set by the runner at runtime)
    """

    def __init__(
        self,
        source_block_id: str,
        source_node_id: str,
        target_block_id: str,
        target_node_id: str,
        pipe_id: str | None = None,
        is_back_edge: bool = False,
    ):
        self.pipe_id: str = pipe_id or str(uuid.uuid4())
        self.source_block_id: str = source_block_id
        self.source_node_id: str = source_node_id
        self.target_block_id: str = target_block_id
        self.target_node_id: str = target_node_id
        # True when this pipe forms the backward arc of a loop cycle.
        # Set by graph analysis; not persisted (recomputed on load).
        self.is_back_edge: bool = is_back_edge
        # Runtime data — cleared between runs, not persisted to disk
        self.messages: list[Message] = []

    def clear(self) -> None:
        """Reset the pipe's message buffer (called before each pipeline run)."""
        self.messages = []

    # ------------------------------------------------------------------
    # Serialisation  (messages are runtime-only; not saved)
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipe_id": self.pipe_id,
            "source_block_id": self.source_block_id,
            "source_node_id": self.source_node_id,
            "target_block_id": self.target_block_id,
            "target_node_id": self.target_node_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConnectorPipe":
        return cls(
            source_block_id=data["source_block_id"],
            source_node_id=data["source_node_id"],
            target_block_id=data["target_block_id"],
            target_node_id=data["target_node_id"],
            pipe_id=data["pipe_id"],
        )

    def __repr__(self) -> str:
        return (
            f"<ConnectorPipe {self.pipe_id[:8]} "
            f"{self.source_block_id[:8]}.{self.source_node_id[:8]} → "
            f"{self.target_block_id[:8]}.{self.target_node_id[:8]}>"
        )
