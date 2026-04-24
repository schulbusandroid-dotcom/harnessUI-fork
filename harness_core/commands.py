"""
core/commands.py — Undo/redo command pattern for canvas operations.

Every action that modifies the pipeline (add block, remove block, add pipe,
remove pipe) is wrapped in a Command object. A CommandStack holds the history
and exposes push/undo/redo. MainWindow owns one stack and passes it to the
scene; the scene calls stack.push(cmd) instead of mutating the pipeline
directly for any undoable operation.

How to add a new undoable action
---------------------------------
1. Subclass Command.
2. Implement execute() — apply the change to scene + pipeline.
3. Implement undo()    — reverse it exactly.
4. In the scene method, call stack.push(MyCommand(...)) instead of the
   direct mutation.

Important: Command objects capture enough state at construction time to
fully reverse the action later. For block removal, this means snapshotting
the block dict and all connected pipes before removing them.
"""

from __future__ import annotations
from abc import ABC, abstractmethod


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------

class Command(ABC):
    """Abstract base for all undoable commands."""

    @abstractmethod
    def execute(self) -> None:
        """Apply the change. Called once by CommandStack.push()."""

    @abstractmethod
    def undo(self) -> None:
        """Reverse the change exactly."""

    def redo(self) -> None:
        """Re-apply after an undo. Default: just call execute() again."""
        self.execute()


# ---------------------------------------------------------------------------
# Concrete commands
# ---------------------------------------------------------------------------

class AddBlockCommand(Command):
    """
    Add a block to the canvas and pipeline.

    Parameters
    ----------
    scene : CanvasScene
    block : BaseBlock — already constructed, not yet in the pipeline
    """

    def __init__(self, scene, block):
        self._scene = scene
        self._block = block

    def execute(self) -> None:
        self._scene.add_block(self._block)

    def undo(self) -> None:
        self._scene.remove_block(self._block.block_id)


class RemoveBlockCommand(Command):
    """
    Remove a block and all its connected pipes.

    Snapshots the block and connected pipes at construction time so
    undo() can restore everything precisely.
    """

    def __init__(self, scene, block_id: str):
        self._scene    = scene
        self._block_id = block_id
        # Snapshot now, before anything is removed
        self._block = scene.pipeline.blocks.get(block_id)
        self._pipes = [
            p for p in scene.pipeline.pipes.values()
            if p.source_block_id == block_id or p.target_block_id == block_id
        ]

    def execute(self) -> None:
        self._scene.remove_block(self._block_id)

    def undo(self) -> None:
        if self._block:
            self._scene.add_block(self._block)
        for pipe in self._pipes:
            self._scene.add_pipe(pipe)


class AddPipeCommand(Command):
    """
    Draw a connector pipe between two nodes.

    Parameters
    ----------
    scene : CanvasScene
    pipe  : ConnectorPipe — constructed, not yet in the pipeline
    """

    def __init__(self, scene, pipe):
        self._scene = scene
        self._pipe  = pipe

    def execute(self) -> None:
        self._scene.add_pipe(self._pipe)

    def undo(self) -> None:
        self._scene.remove_pipe(self._pipe.pipe_id)


class RemovePipeCommand(Command):
    """Remove one connector pipe."""

    def __init__(self, scene, pipe_id: str):
        self._scene   = scene
        self._pipe_id = pipe_id
        self._pipe    = scene.pipeline.pipes.get(pipe_id)

    def execute(self) -> None:
        self._scene.remove_pipe(self._pipe_id)

    def undo(self) -> None:
        if self._pipe:
            self._scene.add_pipe(self._pipe)


class DuplicateBlockCommand(Command):
    """
    Duplicate a block: same type + config, new block_id, no connections,
    offset position.
    """

    def __init__(self, scene, source_block_id: str, offset: tuple = (20, 20)):
        import copy, uuid
        self._scene = scene
        src = scene.pipeline.blocks.get(source_block_id)
        if src is None:
            raise ValueError(f"Block {source_block_id} not found in pipeline")

        # Clone via serialisation so all config fields are deep-copied
        d = src.to_dict()
        import harness_core.block_registry as registry
        cls = registry.get(d["block_type"])
        # Give the clone a fresh ID and offset position
        d["block_id"] = str(uuid.uuid4())
        d["canvas_x"] = src.canvas_x + offset[0]
        d["canvas_y"] = src.canvas_y + offset[1]
        # Regenerate all node IDs so they are unique
        import uuid as _uuid
        for node in d.get("input_nodes", []):
            node["node_id"] = str(_uuid.uuid4())
        for node in d.get("output_nodes", []):
            node["node_id"] = str(_uuid.uuid4())

        self._new_block = cls.from_dict(d)

    def execute(self) -> None:
        self._scene.add_block(self._new_block)

    def undo(self) -> None:
        self._scene.remove_block(self._new_block.block_id)


# ---------------------------------------------------------------------------
# Command stack
# ---------------------------------------------------------------------------

class CommandStack:
    """
    Holds undo/redo history.

    Attributes
    ----------
    max_depth : int
        Maximum number of commands kept. Oldest are dropped when exceeded.
    """

    def __init__(self, max_depth: int = 50):
        self._undo_stack: list[Command] = []
        self._redo_stack: list[Command] = []
        self.max_depth = max_depth

    def push(self, cmd: Command) -> None:
        """Execute a command and add it to the undo history."""
        cmd.execute()
        self._undo_stack.append(cmd)
        if len(self._undo_stack) > self.max_depth:
            self._undo_stack.pop(0)
        # Any new action clears the redo stack
        self._redo_stack.clear()

    def undo(self) -> bool:
        """Undo the last command. Returns True if there was something to undo."""
        if not self._undo_stack:
            return False
        cmd = self._undo_stack.pop()
        cmd.undo()
        self._redo_stack.append(cmd)
        return True

    def redo(self) -> bool:
        """Redo the last undone command. Returns True if there was something to redo."""
        if not self._redo_stack:
            return False
        cmd = self._redo_stack.pop()
        cmd.redo()
        self._undo_stack.append(cmd)
        return True

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def clear(self) -> None:
        """Clear all history. Call when a new pipeline is loaded."""
        self._undo_stack.clear()
        self._redo_stack.clear()

    def __repr__(self) -> str:
        return (
            f"<CommandStack undo={len(self._undo_stack)} "
            f"redo={len(self._redo_stack)} max={self.max_depth}>"
        )
