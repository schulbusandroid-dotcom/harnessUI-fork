"""
core/pipeline.py — A Pipeline is a named collection of blocks and pipes.

Pipelines can be serialised to/from a plain dict (for JSON storage).
The pipeline itself has no execution logic — that lives in runner.py.
"""

from __future__ import annotations
import uuid
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
import harness_core.block_registry as registry


class Pipeline:
    """
    A directed graph of blocks connected by pipes.

    Attributes
    ----------
    pipeline_id : unique identifier
    name        : human-readable label
    blocks      : dict of block_id -> BaseBlock
    pipes       : dict of pipe_id  -> ConnectorPipe
    """

    def __init__(self, name: str = "Untitled Pipeline", pipeline_id: str | None = None):
        self.pipeline_id: str = pipeline_id or str(uuid.uuid4())
        self.name: str = name
        self.blocks: dict[str, BaseBlock] = {}
        self.pipes: dict[str, ConnectorPipe] = {}

    # ------------------------------------------------------------------
    # Block management
    # ------------------------------------------------------------------

    def add_block(self, block: BaseBlock) -> None:
        self.blocks[block.block_id] = block

    def remove_block(self, block_id: str) -> None:
        """Remove a block and all pipes connected to it."""
        self.blocks.pop(block_id, None)
        to_remove = [
            pid for pid, p in self.pipes.items()
            if p.source_block_id == block_id or p.target_block_id == block_id
        ]
        for pid in to_remove:
            self.pipes.pop(pid)

    # ------------------------------------------------------------------
    # Pipe management
    # ------------------------------------------------------------------

    def add_pipe(self, pipe: ConnectorPipe) -> None:
        self.pipes[pipe.pipe_id] = pipe

    def remove_pipe(self, pipe_id: str) -> None:
        self.pipes.pop(pipe_id, None)

    # ------------------------------------------------------------------
    # Convenience queries
    # ------------------------------------------------------------------

    def pipes_into(self, block_id: str) -> list[ConnectorPipe]:
        """Return all pipes whose target is the given block."""
        return [p for p in self.pipes.values() if p.target_block_id == block_id]

    def pipes_from(self, block_id: str) -> list[ConnectorPipe]:
        """Return all pipes whose source is the given block."""
        return [p for p in self.pipes.values() if p.source_block_id == block_id]

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipeline_id": self.pipeline_id,
            "name": self.name,
            "blocks": [b.to_dict() for b in self.blocks.values()],
            "pipes": [p.to_dict() for p in self.pipes.values()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Pipeline":
        pipeline = cls(
            name=data["name"],
            pipeline_id=data["pipeline_id"],
        )
        for block_data in data.get("blocks", []):
            block_cls = registry.get(block_data["block_type"])
            block = block_cls.from_dict(block_data)
            pipeline.blocks[block.block_id] = block
        for pipe_data in data.get("pipes", []):
            pipe = ConnectorPipe.from_dict(pipe_data)
            pipeline.pipes[pipe.pipe_id] = pipe
        return pipeline

    def __repr__(self) -> str:
        return (
            f"<Pipeline {self.pipeline_id[:8]} name={self.name!r} "
            f"blocks={len(self.blocks)} pipes={len(self.pipes)}>"
        )
