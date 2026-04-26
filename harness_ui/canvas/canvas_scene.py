"""
ui/canvas/canvas_scene.py — QGraphicsScene managing all visual items.

Bridges the visual layer and the core Pipeline. All structural changes
go through here: the pipeline is updated first, then the visual items.
Undoable operations use the CommandStack when one is attached.

Pipe-drawing state machine
---------------------------
  IDLE      normal operation
  DRAWING   user clicked an output node; ghost pipe follows mouse
"""

from __future__ import annotations
import uuid
from PyQt6.QtWidgets import QGraphicsScene, QGraphicsItem
from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor

from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
from harness_core.graph import auto_layout, find_back_edge_ids
from .block_item import BlockItem
from .node_item import NodeItem
from .pipe_item import PipeItem


class CanvasScene(QGraphicsScene):
    """
    Owns all BlockItems, NodeItems, and PipeItems.

    Attributes
    ----------
    pipeline        : core Pipeline this scene visualises
    command_stack   : optional CommandStack; set by MainWindow
    _block_items    : dict[block_id  -> BlockItem]
    _pipe_items     : dict[pipe_id   -> PipeItem]
    _drawing        : True while a pipe is being drawn
    _ghost_pipe     : temporary PipeItem following the mouse
    _draw_source    : NodeItem where drawing started

    Signals
    -------
    display_block_selected(block_id, block)
        Emitted when a Display Block is selected on the canvas.
        Carries the block_id string and the DisplayBlock object.
    """

    display_block_selected = pyqtSignal(str, object)

    def __init__(self, pipeline: Pipeline | None = None, parent=None):
        super().__init__(parent)
        self.pipeline: Pipeline = pipeline or Pipeline(name="Untitled")
        self.command_stack = None      # set by MainWindow after construction
        self._block_items: dict[str, BlockItem] = {}
        self._pipe_items:  dict[str, PipeItem]  = {}
        self._drawing      = False
        self._ghost_pipe: PipeItem | None = None
        self._draw_source: NodeItem | None = None

        self.setBackgroundBrush(QColor("#1a1a2e"))
        self.setSceneRect(-4000, -4000, 8000, 8000)

        self.selectionChanged.connect(self._on_selection_changed_internal)

    # ------------------------------------------------------------------
    # Internal selection handler
    # ------------------------------------------------------------------

    def _on_selection_changed_internal(self) -> None:
        """Emit display_block_selected when a Display Block is selected."""
        selected = [i for i in self.selectedItems() if isinstance(i, BlockItem)]
        for item in selected:
            if item.block.BLOCK_TYPE == "display":
                self.display_block_selected.emit(item.block_id, item.block)
                return

    # ------------------------------------------------------------------
    # Block management (raw — no command stack)
    # ------------------------------------------------------------------

    def add_block(self, block: BaseBlock) -> BlockItem:
        """Add block to pipeline and scene. Returns the new BlockItem."""
        if block.block_id not in self.pipeline.blocks:
            self.pipeline.add_block(block)
        item = BlockItem(block)
        self._block_items[block.block_id] = item
        self.addItem(item)
        return item

    def remove_block(self, block_id: str) -> None:
        """Remove block and all connected pipes from scene and pipeline."""
        connected = [
            pid for pid, p in self.pipeline.pipes.items()
            if p.source_block_id == block_id or p.target_block_id == block_id
        ]
        for pid in connected:
            self.remove_pipe(pid)
        item = self._block_items.pop(block_id, None)
        if item:
            self.removeItem(item)
        self.pipeline.remove_block(block_id)

    # ------------------------------------------------------------------
    # Pipe management (raw — no command stack)
    # ------------------------------------------------------------------

    def add_pipe(self, pipe: ConnectorPipe) -> PipeItem | None:
        """Add pipe to pipeline and scene. Returns the new PipeItem or None."""
        src_block = self._block_items.get(pipe.source_block_id)
        tgt_block = self._block_items.get(pipe.target_block_id)
        if src_block is None or tgt_block is None:
            return None
        src_node = src_block.get_node_item(pipe.source_node_id)
        tgt_node = tgt_block.get_node_item(pipe.target_node_id)
        if src_node is None or tgt_node is None:
            return None
        if pipe.pipe_id not in self.pipeline.pipes:
            self.pipeline.add_pipe(pipe)
        p_item = PipeItem(pipe.pipe_id, src_node, tgt_node)
        self._pipe_items[pipe.pipe_id] = p_item
        self.addItem(p_item)
        self._refresh_back_edges()
        return p_item

    def remove_pipe(self, pipe_id: str) -> None:
        """Remove pipe from scene and pipeline."""
        item = self._pipe_items.pop(pipe_id, None)
        if item:
            self.removeItem(item)
        self.pipeline.remove_pipe(pipe_id)
        self._refresh_back_edges()

    # ------------------------------------------------------------------
    # Undoable operations — go through CommandStack when available
    # ------------------------------------------------------------------

    def add_block_undoable(self, block: BaseBlock) -> None:
        """Add a block via the command stack (undoable)."""
        from harness_core.commands import AddBlockCommand
        if self.command_stack:
            self.command_stack.push(AddBlockCommand(self, block))
        else:
            self.add_block(block)

    def remove_block_undoable(self, block_id: str) -> None:
        from harness_core.commands import RemoveBlockCommand
        if self.command_stack:
            self.command_stack.push(RemoveBlockCommand(self, block_id))
        else:
            self.remove_block(block_id)

    def add_pipe_undoable(self, pipe: ConnectorPipe) -> None:
        from harness_core.commands import AddPipeCommand
        if self.command_stack:
            self.command_stack.push(AddPipeCommand(self, pipe))
        else:
            self.add_pipe(pipe)

    def remove_pipe_undoable(self, pipe_id: str) -> None:
        from harness_core.commands import RemovePipeCommand
        if self.command_stack:
            self.command_stack.push(RemovePipeCommand(self, pipe_id))
        else:
            self.remove_pipe(pipe_id)

    def duplicate_block(self, block_id: str) -> None:
        """Duplicate a block (undoable). New block has offset position."""
        from harness_core.commands import DuplicateBlockCommand
        try:
            cmd = DuplicateBlockCommand(self, block_id)
        except ValueError:
            return
        if self.command_stack:
            self.command_stack.push(cmd)
        else:
            cmd.execute()

    # ------------------------------------------------------------------
    # Pipe drawing state machine
    # ------------------------------------------------------------------

    def begin_pipe_draw(self, source_node: NodeItem) -> None:
        if self._drawing:
            self.cancel_pipe_draw()
        self._drawing = True
        self._draw_source = source_node
        ghost = PipeItem("__ghost__", source_node, ghost=True)
        ghost.set_ghost_target(source_node.center_scene_pos())
        self._ghost_pipe = ghost
        self.addItem(ghost)

    def update_pipe_draw(self, scene_pos: QPointF) -> None:
        if self._ghost_pipe:
            self._ghost_pipe.set_ghost_target(scene_pos)
            self._highlight_nodes_near(scene_pos)

    def finish_pipe_draw(self, target_node: NodeItem) -> bool:
        """Validate and create a pipe. Returns True on success."""
        if not self._drawing or self._draw_source is None:
            return False

        src = self._draw_source
        valid = (
            src.kind == "output" and
            target_node.kind == "input" and
            src is not target_node
        )
        if not valid:
            self.cancel_pipe_draw()
            return False

        src_block_id = self._node_to_block_id(src)
        tgt_block_id = self._node_to_block_id(target_node)
        if src_block_id is None or tgt_block_id is None or src_block_id == tgt_block_id:
            self.cancel_pipe_draw()
            return False

        pipe = ConnectorPipe(
            source_block_id=src_block_id,
            source_node_id =src.node_id,
            target_block_id=tgt_block_id,
            target_node_id =target_node.node_id,
        )
        self._cancel_ghost()
        self._drawing = False
        self._draw_source = None
        self._reset_node_highlights()
        self.add_pipe_undoable(pipe)
        return True

    def cancel_pipe_draw(self) -> None:
        self._cancel_ghost()
        self._drawing = False
        self._draw_source = None
        self._reset_node_highlights()

    # ------------------------------------------------------------------
    # Block moved → redraw connected pipes
    # ------------------------------------------------------------------

    def on_block_moved(self, block_id: str) -> None:
        for pipe in self.pipeline.pipes.values():
            if pipe.source_block_id == block_id or pipe.target_block_id == block_id:
                p_item = self._pipe_items.get(pipe.pipe_id)
                if p_item:
                    p_item.update_path()

    def remove_pipes_for_node(self, block_id: str, node_id: str) -> None:
        """Remove all pipes whose source or target is the given node."""
        to_remove = [
            pid for pid, p in self.pipeline.pipes.items()
            if (p.source_block_id == block_id and p.source_node_id == node_id)
            or (p.target_block_id == block_id and p.target_node_id == node_id)
        ]
        for pid in to_remove:
            self.remove_pipe(pid)

    # ------------------------------------------------------------------
    # Delete / select all
    # ------------------------------------------------------------------

    def delete_selected(self) -> None:
        """Remove all selected blocks and pipes (undoable)."""
        selected = self.selectedItems()
        pipe_ids  = [i.pipe_id  for i in selected if isinstance(i, PipeItem)]
        block_ids = [i.block_id for i in selected if isinstance(i, BlockItem)]
        for pid in pipe_ids:
            self.remove_pipe_undoable(pid)
        for bid in block_ids:
            self.remove_block_undoable(bid)

    def selectAll(self) -> None:
        for item in self.items():
            item.setSelected(True)

    # ------------------------------------------------------------------
    # Load pipeline + auto-layout
    # ------------------------------------------------------------------

    def load_pipeline(self, pipeline: Pipeline) -> None:
        """Clear scene and rebuild from pipeline. Applies auto-layout if needed."""
        # Remove pipes before blocks: PipeItems hold Python references to NodeItem
        # objects that are children of BlockItems. Using explicit removeItem() ensures
        # PyQt6/SIP transfers C++ ownership back to Python for each item individually,
        # so the wrappers are properly invalidated before the C++ objects are deleted.
        # QGraphicsScene.clear() bulk-deletes C++ objects without this per-item
        # ownership handoff, which can leave NodeItem Python wrappers pointing at freed
        # C++ memory — causing a silent segfault on the next delete operation.
        for p_item in list(self._pipe_items.values()):
            self.removeItem(p_item)
        self._pipe_items.clear()

        for b_item in list(self._block_items.values()):
            self.removeItem(b_item)
        self._block_items.clear()

        if self._ghost_pipe:
            if self._ghost_pipe.scene():
                self.removeItem(self._ghost_pipe)
            self._ghost_pipe = None
        self._draw_source = None
        self._drawing = False
        self.pipeline = pipeline

        # Auto-layout any blocks that have no saved position
        positions = auto_layout(pipeline)
        for bid, (x, y) in positions.items():
            block = pipeline.blocks.get(bid)
            if block:
                block.canvas_x = x
                block.canvas_y = y

        for block in pipeline.blocks.values():
            self.add_block(block)
        for pipe in pipeline.pipes.values():
            self.add_pipe(pipe)
        self._refresh_back_edges()

    def sync_positions(self) -> None:
        """Write each BlockItem's scene pos back to block.canvas_x/y."""
        for bid, item in self._block_items.items():
            pos = item.pos()
            block = self.pipeline.blocks.get(bid)
            if block:
                block.canvas_x = pos.x()
                block.canvas_y = pos.y()

    # ------------------------------------------------------------------
    # Status updates from runner
    # ------------------------------------------------------------------

    def set_block_status(self, block_id: str, status: str) -> None:
        item = self._block_items.get(block_id)
        if item:
            item.set_status(status)

    def reset_block_statuses(self) -> None:
        """Reset all block tints to pending (called before a new run)."""
        for item in self._block_items.values():
            item.set_status("pending")
            item.set_loop_badge(0, 0)   # clear any iteration badges

    def set_loop_iteration(
        self, block_id: str, iteration: int, max_iterations: int
    ) -> None:
        """Update the iteration badge on a LoopControllerBlock during a run."""
        item = self._block_items.get(block_id)
        if item:
            item.set_loop_badge(iteration, max_iterations)

    def _refresh_back_edges(self) -> None:
        """Recompute which pipes are back-edges and update their visual style."""
        try:
            back_ids = find_back_edge_ids(self.pipeline)
        except Exception:
            return
        for pipe_id, p_item in self._pipe_items.items():
            p_item.set_back_edge(pipe_id in back_ids)

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if self._drawing:
            xform = self.views()[0].transform() if self.views() else \
                __import__("PyQt6.QtGui", fromlist=["QTransform"]).QTransform()
            item = self.itemAt(event.scenePos(), xform)
            if isinstance(item, NodeItem):
                self.finish_pipe_draw(item)
            else:
                self.cancel_pipe_draw()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drawing:
            self.update_pipe_draw(event.scenePos())
        super().mouseMoveEvent(event)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _cancel_ghost(self) -> None:
        if self._ghost_pipe:
            if self._ghost_pipe.scene():
                self.removeItem(self._ghost_pipe)
            self._ghost_pipe = None

    def _node_to_block_id(self, node_item: NodeItem) -> str | None:
        for bid, block_item in self._block_items.items():
            if node_item in block_item.node_items():
                return bid
        return None

    def _highlight_nodes_near(self, pos: QPointF) -> None:
        threshold = 20
        src_block_id = self._node_to_block_id(self._draw_source) if self._draw_source else None
        for bid, block_item in self._block_items.items():
            for ni in block_item.node_items():
                dist = (ni.center_scene_pos() - pos).manhattanLength()
                if dist < threshold:
                    if ni.kind == "input" and bid != src_block_id:
                        ni.set_draw_state("valid")
                    else:
                        ni.set_draw_state("invalid")
                else:
                    ni.set_draw_state("default")

    def _reset_node_highlights(self) -> None:
        for block_item in self._block_items.values():
            for ni in block_item.node_items():
                ni.set_draw_state("default")
