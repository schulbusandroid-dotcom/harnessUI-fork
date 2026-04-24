"""
ui/canvas/pipe_item.py — Bézier curve connecting two NodeItems.

Visual states
-------------
  normal        solid light-grey line (left-to-right flow)
  back-edge     dashed amber arc curving above the blocks (loop feedback)
  selected      bright white line
  ghost         dashed semi-transparent line (while user is drawing)
"""

from __future__ import annotations
from PyQt6.QtWidgets import QGraphicsPathItem, QGraphicsItem
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPen, QPainterPath, QColor

COL_NORMAL    = QColor("#888888")
COL_SELECTED  = QColor("#ffffff")
COL_GHOST     = QColor(200, 200, 200, 120)
COL_BACK_EDGE = QColor("#e67e22")   # amber — visually distinct loop feedback

PIPE_WIDTH       = 2.0
PIPE_WIDTH_GHOST = 1.5
CTRL_OFFSET      = 80    # horizontal pull of forward Bézier control points
BACK_EDGE_LIFT   = 90    # how far above the blocks the back-edge arc rises


class PipeItem(QGraphicsPathItem):
    """
    A cubic Bézier curve between a source NodeItem and a target NodeItem.

    For ghost pipes the target position is a plain QPointF that is updated
    on every mouse move. For real pipes both endpoints are NodeItems.

    Back-edge pipes (loop feedback) draw as an upward arc in amber so they
    are visually distinct from normal forward-flow connections.
    """

    def __init__(
        self,
        pipe_id: str,
        source_node_item,         # NodeItem | None  (None only for ghost)
        target_node_item=None,    # NodeItem | None
        ghost: bool = False,
    ):
        super().__init__()
        self._pipe_id   = pipe_id
        self._source_node = source_node_item
        self._target_node = target_node_item
        self._ghost       = ghost
        self._is_back_edge: bool = False
        self._ghost_target_pos: QPointF | None = None

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not ghost)
        self.setZValue(1)
        self._apply_style()
        self.update_path()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def pipe_id(self) -> str:
        return self._pipe_id

    @property
    def is_back_edge(self) -> bool:
        return self._is_back_edge

    def set_back_edge(self, value: bool) -> None:
        """Mark this pipe as a loop back-edge and refresh its appearance."""
        if self._is_back_edge == value:
            return
        self._is_back_edge = value
        self._apply_style()
        self.update_path()

    def set_ghost_target(self, pos: QPointF) -> None:
        self._ghost_target_pos = pos
        self.update_path()

    def set_target_node(self, node_item) -> None:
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

        if self._is_back_edge:
            # Arc above the blocks: control points go upward so the curve
            # loops visibly over the top of the pipeline layout.
            lift = BACK_EDGE_LIFT
            path.cubicTo(
                QPointF(src.x(), src.y() - lift),
                QPointF(tgt.x(), tgt.y() - lift),
                tgt,
            )
        else:
            # Standard left-to-right S-curve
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
            pen.setColor(COL_SELECTED if value else self._base_colour())
            self.setPen(pen)
        return super().itemChange(change, value)

    # ------------------------------------------------------------------
    # Style helpers
    # ------------------------------------------------------------------

    def _base_colour(self) -> QColor:
        if self._ghost:
            return COL_GHOST
        if self._is_back_edge:
            return COL_BACK_EDGE
        return COL_NORMAL

    def _apply_style(self) -> None:
        colour = self._base_colour()
        width  = PIPE_WIDTH_GHOST if self._ghost else PIPE_WIDTH

        if self._ghost:
            pen = QPen(colour, width, Qt.PenStyle.DashLine)
        elif self._is_back_edge:
            pen = QPen(colour, width, Qt.PenStyle.DashLine)
        else:
            pen = QPen(colour, width)

        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        self.setPen(pen)
        self.setBrush(QColor(0, 0, 0, 0))
