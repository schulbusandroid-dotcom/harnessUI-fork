"""
ui/canvas/pipe_item.py — Bézier curve connecting two NodeItems.

Each PipeItem corresponds to one ConnectorPipe in the core pipeline.
The curve is drawn as a cubic Bézier: the control points extend
horizontally from each endpoint to create a smooth S-shape.

Visual states
-------------
  normal  solid light-grey line
  selected  bright white line
  ghost   dashed semi-transparent line (while user is drawing a new pipe)
"""

from __future__ import annotations
from PyQt6.QtWidgets import QGraphicsPathItem, QGraphicsItem
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPen, QPainterPath, QColor

COL_NORMAL   = QColor("#888888")
COL_SELECTED = QColor("#ffffff")
COL_GHOST    = QColor(200, 200, 200, 120)

PIPE_WIDTH       = 2.0
PIPE_WIDTH_GHOST = 1.5
CTRL_OFFSET      = 80   # horizontal pull of Bézier control points


class PipeItem(QGraphicsPathItem):
    """
    A cubic Bézier curve between a source NodeItem and a target NodeItem.

    For a ghost pipe (being drawn), target_pos is a plain QPointF that
    gets updated on every mouse move. For a real pipe, both endpoints
    are NodeItems whose scene positions are read dynamically.
    """

    def __init__(
        self,
        pipe_id: str,
        source_node_item,          # NodeItem | None (None for ghost)
        target_node_item=None,     # NodeItem | None
        ghost: bool = False,
    ):
        super().__init__()
        self._pipe_id = pipe_id
        self._source_node = source_node_item
        self._target_node = target_node_item
        self._ghost = ghost
        self._ghost_target_pos: QPointF | None = None

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not ghost)
        self.setZValue(1)   # draw above background, below blocks
        self._apply_style()
        self.update_path()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def pipe_id(self) -> str:
        return self._pipe_id

    def set_ghost_target(self, pos: QPointF) -> None:
        """Update the free end of a ghost pipe to follow the mouse."""
        self._ghost_target_pos = pos
        self.update_path()

    def set_target_node(self, node_item) -> None:
        """Finalise this pipe by attaching it to a real target node."""
        self._target_node = node_item
        self._ghost = False
        self._apply_style()
        self.update_path()

    def set_ghost(self, is_ghost: bool) -> None:
        self._ghost = is_ghost
        self._apply_style()
        self.update_path()

    def update_path(self) -> None:
        """Recalculate the Bézier path from current endpoint positions."""
        if self._source_node is None:
            return

        src = self._source_node.center_scene_pos()

        if self._ghost and self._ghost_target_pos is not None:
            tgt = self._ghost_target_pos
        elif self._target_node is not None:
            tgt = self._target_node.center_scene_pos()
        else:
            return

        path = QPainterPath(src)
        cx1 = src.x() + CTRL_OFFSET
        cx2 = tgt.x() - CTRL_OFFSET
        path.cubicTo(
            QPointF(cx1, src.y()),
            QPointF(cx2, tgt.y()),
            tgt,
        )
        self.setPath(path)

    # ------------------------------------------------------------------
    # Selection feedback
    # ------------------------------------------------------------------

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedChange:
            pen = self.pen()
            pen.setColor(COL_SELECTED if value else COL_NORMAL)
            self.setPen(pen)
        return super().itemChange(change, value)

    # ------------------------------------------------------------------
    # Style helpers
    # ------------------------------------------------------------------

    def _apply_style(self) -> None:
        if self._ghost:
            pen = QPen(COL_GHOST, PIPE_WIDTH_GHOST, Qt.PenStyle.DashLine)
        else:
            pen = QPen(COL_NORMAL, PIPE_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        self.setPen(pen)
        self.setBrush(Qt.BrushStyle.NoBrush)
