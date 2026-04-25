"""
core/block_registry.py — Maps block type strings to their classes.

This is the single place you touch when adding a new block type.
The registry is used by:
  - pipeline_store.py  when deserialising a saved pipeline
  - The UI sidebar     when listing available blocks to drop onto the canvas

How to add a new block type
----------------------------
1. Create your class in core/blocks/my_new_block.py
2. Import it here
3. Call register() with its BLOCK_TYPE string
That's it — the rest of the system picks it up automatically.
"""

from __future__ import annotations
from typing import Type
from harness_core.blocks.base_block import BaseBlock

# --- Import all built-in block types ---
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock
from harness_core.blocks.display_block import DisplayBlock
from harness_core.blocks.start_block import StartBlock
from harness_core.blocks.pause_block import PauseBlock
from harness_core.blocks.stop_block import StopBlock
from harness_core.blocks.loop_controller_block import LoopControllerBlock
from harness_core.blocks.decider_block import DeciderBlock

# Registry dict: type_string -> class
_REGISTRY: dict[str, Type[BaseBlock]] = {}


def register(cls: Type[BaseBlock]) -> None:
    """Register a block class by its BLOCK_TYPE string."""
    if not hasattr(cls, "BLOCK_TYPE"):
        raise ValueError(f"{cls} has no BLOCK_TYPE attribute.")
    _REGISTRY[cls.BLOCK_TYPE] = cls


def get(block_type: str) -> Type[BaseBlock]:
    """Return the class for a given block type string."""
    if block_type not in _REGISTRY:
        raise KeyError(
            f"Unknown block type: {block_type!r}. "
            f"Available types: {list(_REGISTRY.keys())}"
        )
    return _REGISTRY[block_type]


def all_types() -> list[str]:
    """Return a sorted list of all registered block type strings."""
    return sorted(_REGISTRY.keys())


def instantiate(block_type: str, **kwargs) -> BaseBlock:
    """Convenience: create a new block instance of the given type."""
    cls = get(block_type)
    return cls(**kwargs)


# --- Register built-in block types at import time ---
register(AgentBlock)
register(UserInputBlock)
register(SplitterBlock)
register(CombineBlock)
register(DisplayBlock)
register(StartBlock)
register(PauseBlock)
register(StopBlock)
register(LoopControllerBlock)
register(DeciderBlock)
