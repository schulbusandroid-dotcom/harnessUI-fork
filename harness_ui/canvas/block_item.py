"""
ui/canvas/block_item.py — Draggable rectangle representing one pipeline block.

Each BlockItem owns a set of NodeItems positioned along its left
(inputs) and right (outputs) edges.  Moving the block automatically
triggers all attached PipeItems to redraw their paths.

Block type accent colours
-------------------------
  user_input  #9b59b6  purple
  agent       #2980b9  blue
  splitter    #e67e22  orange
  combine     #27ae60  green
  display     #16a085  teal
  (fallback)  #555555  grey

Execution status colours (body tint)
-------------------------------------
  pending     default dark body
  running     #f39c12  amber
  done        #27ae60  green
  failed      #c0392b  red
  skipped     #555555  grey
"""

from __future__ import annotations
from PyQt6.QtWidgets import (
    QGraphicsItem, QGraphicsRectItem, QGraphicsTextItem,
    QGraphicsDropShadowEffect,
)
from PyQt6.QtCore import QRectF, Qt, QPointF
from PyQt6.QtGui import (
    QBrush, QPen, QColor, QPainter, QPainterPath, QFont,
)

from harness_core.blocks.base_block import BaseBlock
from .node_item import NodeItem

# ── Sizing ────────────────────────────────────────────────────────────────
BLOCK_WIDTH      = 180
BLOCK_MIN_HEIGHT = 80
TITLE_HEIGHT     = 28
NODE_SPACING     = 22    # vertical gap between node dots
NODE_MARGIN_TOP  = TITLE_HEIGHT + 14

# ── Colours ───────────────────────────────────────────────────────────────
ACCENT: dict[str, str] = {
    "user_input":      "#9b59b6",
    "agent":           "#2980b9",
    "splitter":        "#e67e22",
    "combine":         "#27ae60",
    "display":         "#16a085",
    "start":           "#2ecc71",
    "pause":           "#f39c12",
    "stop":            "#c0392b",
    "loop_controller": "#8e44ad",   # deep purple — visually distinct loop anchor
}
ACCENT_DEFAULT  = "#555566"
BODY_COLOUR     = QColor("#2a2a3e")
TITLE_COLOUR    = QColor("#1e1e2e")
TEXT_LIGHT      = QColor("#e0e0e0")
TEXT_DIM        = QColor("#888899")
BORDER_DEFAULT  = QColor("#44445a")
BORDER_SELECTED = QColor("#ffffff")

STATUS_COLOURS: dict[str, QColor] = {
    "running": QColor("#f39c12"),
    "done":    QColor("#27ae60"),
    "failed":  QColor("#c0392b"),
    "skipped": QColor("#555555"),
}


class BlockItem(QGraphicsItem):
    """
    Draggable, selectable visual representation of a BaseBlock.

    Owns child NodeItems that are repositioned whenever the block
    dimensions change (e.g. when node count changes).
    
    JITTER BUG FIX: Store and sync block position immediately during drag
    to prevent stale node coordinates from being used when pipes redraw.
    """

    def __init__(self, block: BaseBlock, parent=None):
        super().__init__(parent)
        self._block = block
        self._status = "pending"
        self._loop_badge: str = ""   # e.g. "3 / 10" shown on LoopControllerBlock
        self._node_items: dict[str, NodeItem] = {}   # node_id -> NodeItem
        self._last_synced_pos = QPointF(block.canvas_x, block.canvas_y)

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setPos(block.canvas_x, block.canvas_y)
        self.setZValue(5)

        # Shadow for depth
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(shadow)

        self._build_node_items()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def block_id(self) -> str:
        return self._block.block_id

    @property
    def block(self) -> BaseBlock:
        return self._block

    def set_status(self, status: str) -> None:
        """Update the visual tint to reflect execution status."""
        self._status = status
        self.update()

    def set_loop_badge(self, iteration: int, max_iterations: int) -> None:
        """Display the current loop iteration count on a LoopControllerBlock."""
        self._loop_badge = f"{iteration} / {max_iterations}"
        self.update()

    def node_items(self) -> list[NodeItem]:
        return list(self._node_items.values())

    def get_node_item(self, node_id: str) -> NodeItem | None:
        return self._node_items.get(node_id)

    def rebuild_nodes(self) -> None:
        """
        Rebuild NodeItems after the block's node list changed
        (e.g. splitter gained an output, combine lost an input).
        Existing node items are removed and recreated.
        """
        for ni in list(self._node_items.values()):
            ni.setParentItem(None)
        self._node_items.clear()
        self._build_node_items()
        self.update()

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def _block_height(self) -> int:
        n = max(
            len(self._block.input_nodes),
            len(self._block.output_nodes),
        )
        return max(BLOCK_MIN_HEIGHT, NODE_MARGIN_TOP + n * NODE_SPACING + 10)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, BLOCK_WIDTH, self._block_height())

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.boundingRect(), 8, 8)
        return path

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect   = self.boundingRect()
        radius = 8
        accent = QColor(ACCENT.get(self._block.BLOCK_TYPE, ACCENT_DEFAULT))

        # Body fill — tinted by status if running/done/failed/skipped
        body_col = STATUS_COLOURS.get(self._status, BODY_COLOUR)
        body_path = QPainterPath()
        body_path.addRoundedRect(rect, radius, radius)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(body_col))
        painter.drawPath(body_path)

        # Title bar — accent colour strip at the top
        title_rect = QRectF(0, 0, BLOCK_WIDTH, TITLE_HEIGHT)
        title_path = QPainterPath()
        title_path.addRoundedRect(title_rect, radius, radius)
        # Square off the bottom corners of the title bar
        title_path.addRect(QRectF(0, radius, BLOCK_WIDTH, TITLE_HEIGHT - radius))
        painter.setBrush(QBrush(accent))
        painter.drawPath(title_path)

        # Border — white when selected, dim otherwise
        border_col = BORDER_SELECTED if self.isSelected() else BORDER_DEFAULT
        painter.setPen(QPen(border_col, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)

        # Block name in title bar
        painter.setPen(TEXT_LIGHT)
        font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(
            QRectF(10, 0, BLOCK_WIDTH - 20, TITLE_HEIGHT),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._block.name,
        )

        # Block type label below title
        painter.setPen(TEXT_DIM)
        font2 = QFont("Segoe UI", 7)
        painter.setFont(font2)
        painter.drawText(
            QRectF(10, TITLE_HEIGHT + 2, BLOCK_WIDTH - 20, 14),
            Qt.AlignmentFlag.AlignLeft,
            self._block.BLOCK_TYPE,
        )

        # Node labels
        painter.setPen(TEXT_DIM)
        font3 = QFont("Segoe UI", 7)
        painter.setFont(font3)
        for i, node in enumerate(self._block.input_nodes):
            y = NODE_MARGIN_TOP + i * NODE_SPACING
            painter.drawText(
                QRectF(14, y - 6, BLOCK_WIDTH // 2 - 14, 14),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                node.label,
            )
        for i, node in enumerate(self._block.output_nodes):
            y = NODE_MARGIN_TOP + i * NODE_SPACING
            painter.drawText(
                QRectF(BLOCK_WIDTH // 2, y - 6, BLOCK_WIDTH // 2 - 14, 14),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                node.label,
            )

        # Loop iteration badge (only for LoopControllerBlock while running)
        if self._loop_badge and self._block.BLOCK_TYPE == "loop_controller":
            badge_rect = QRectF(0, rect.height() - 18, BLOCK_WIDTH, 16)
            painter.setPen(QColor("#e67e22"))
            font4 = QFont("Segoe UI", 7, QFont.Weight.Bold)
            painter.setFont(font4)
            painter.drawText(
                badge_rect,
                Qt.AlignmentFlag.AlignCenter,
                f"iter {self._loop_badge}",
            )

    # ------------------------------------------------------------------
    # Node construction and positioning
    # ------------------------------------------------------------------

    def _build_node_items(self) -> None:
        for i, node in enumerate(self._block.input_nodes):
            ni = NodeItem(node, parent=self)
            ni.setPos(0, NODE_MARGIN_TOP + i * NODE_SPACING)
            self._node_items[node.node_id] = ni

        for i, node in enumerate(self._block.output_nodes):
            ni = NodeItem(node, parent=self)
            ni.setPos(BLOCK_WIDTH, NODE_MARGIN_TOP + i * NODE_SPACING)
            self._node_items[node.node_id] = ni

    def update_node_positions(self) -> None:
        """Reposition existing NodeItems — called after node list changes."""
        for i, node in enumerate(self._block.input_nodes):
            ni = self._node_items.get(node.node_id)
            if ni:
                ni.setPos(0, NODE_MARGIN_TOP + i * NODE_SPACING)
        for i, node in enumerate(self._block.output_nodes):
            ni = self._node_items.get(node.node_id)
            if ni:
                ni.setPos(BLOCK_WIDTH, NODE_MARGIN_TOP + i * NODE_SPACING)

    def add_node_item(self, node) -> "NodeItem":
        """Add a single NodeItem for a newly added node without touching existing items."""
        is_input = node.kind == "input"
        nodes = self._block.input_nodes if is_input else self._block.output_nodes
        idx = next(i for i, n in enumerate(nodes) if n.node_id == node.node_id)
        x = 0 if is_input else BLOCK_WIDTH
        self.prepareGeometryChange()
        ni = NodeItem(node, parent=self)
        ni.setPos(x, NODE_MARGIN_TOP + idx * NODE_SPACING)
        self._node_items[node.node_id] = ni
        self.update()
        return ni

    def remove_node_item(self, node_id: str) -> None:
        """Remove a single NodeItem for a deleted node without touching existing items."""
        ni = self._node_items.pop(node_id, None)
        if ni:
            scene = ni.scene()
            if scene:
                scene.removeItem(ni)
            else:
                ni.setParentItem(None)
        self.prepareGeometryChange()
        self.update()

    # ------------------------------------------------------------------
    # Drag — notify pipes to redraw
    # ------------------------------------------------------------------

    def _canonical_pos(self) -> QPointF:
        """Return pos() converted to canonical (unzoomed) coordinates."""
        pos = self.pos()
        scene = self.scene()
        if scene is not None:
            views = scene.views()
            if views and hasattr(views[0], 'scene_pos_to_canonical'):
                return views[0].scene_pos_to_canonical(pos)
        return pos

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            # Sync canonical (zoom-inverted) position so canvas_x/y always holds
            # unzoomed coordinates. Without zoom inversion, dragging at non-100%
            # zoom stores scaled scene coords, causing pipes to redraw from wrong
            # endpoints and blocks to jump on the next drag.
            canonical = self._canonical_pos()
            if canonical != self._last_synced_pos:
                self._last_synced_pos = canonical
                self._block.canvas_x = canonical.x()
                self._block.canvas_y = canonical.y()

            # Tell all pipes whose endpoint is this block to redraw
            scene = self.scene()
            if scene is not None:
                scene.on_block_moved(self.block_id)
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        # Persist final canonical position back to core block.
        canonical = self._canonical_pos()
        self._block.canvas_x = canonical.x()
        self._block.canvas_y = canonical.y()
        self._last_synced_pos = canonical
