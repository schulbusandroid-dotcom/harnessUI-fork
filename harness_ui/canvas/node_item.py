"""
ui/canvas/node_item.py — Connection dot on the edge of a BlockItem.

Each NodeItem represents one Node from harness_core.message. Input nodes sit on
the left edge, output nodes on the right edge of their parent BlockItem.

Visual states
-------------
  default       dark grey fill, white border
  hover         bright white fill
  draw_valid    green — valid pipe target while the user is drawing
  draw_invalid  red   — incompatible node while the user is drawing
"""

from __future__ import annotations
from PyQt6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QPen, QColor

from harness_core.message import Node

NODE_RADIUS = 6          # visual radius in pixels
NODE_DIAMETER = NODE_RADIUS * 2

# Colours
COL_DEFAULT  = QColor("#3d3d3d")
COL_BORDER   = QColor("#888888")
COL_HOVER    = QColor("#ffffff")
COL_VALID    = QColor("#27ae60")
COL_INVALID  = QColor("#c0392b")


class NodeItem(QGraphicsEllipseItem):
    """
    A small circle on the edge of a BlockItem.

    Attributes
    ----------
    _node     : the core Node this item represents
    _state    : visual state string ("default"|"hover"|"valid"|"invalid")
    """

    def __init__(self, node: Node, parent: QGraphicsItem):
        super().__init__(
            -NODE_RADIUS, -NODE_RADIUS, NODE_DIAMETER, NODE_DIAMETER,
            parent,
        )
        self._node = node
        self._state = "default"

        self.setAcceptHoverEvents(True)
        self.setZValue(10)   # draw on top of block body
        self._apply_style()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def node_id(self) -> str:
        return self._node.node_id

    @property
    def kind(self) -> str:
        return self._node.kind   # "input" | "output"

    @property
    def label(self) -> str:
        return self._node.label

    def center_scene_pos(self) -> QPointF:
        """Centre of this node in scene coordinates."""
        return self.mapToScene(QPointF(0, 0))

    def set_draw_state(self, state: str) -> None:
        """
        Set highlight state during pipe drawing.
        state: "default" | "hover" | "valid" | "invalid"
        """
        self._state = state
        self._apply_style()

    # ------------------------------------------------------------------
    # Hover events
    # ------------------------------------------------------------------

    def hoverEnterEvent(self, event) -> None:
        if self._state == "default":
            self._state = "hover"
            self._apply_style()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        if self._state == "hover":
            self._state = "default"
            self._apply_style()
        super().hoverLeaveEvent(event)

    # ------------------------------------------------------------------
    # Style
    # ------------------------------------------------------------------

    def _apply_style(self) -> None:
        colour = {
            "default": COL_DEFAULT,
            "hover":   COL_HOVER,
            "valid":   COL_VALID,
            "invalid": COL_INVALID,
        }.get(self._state, COL_DEFAULT)

        self.setBrush(QBrush(colour))
        border = COL_VALID if self._state == "valid" else (
            COL_INVALID if self._state == "invalid" else COL_BORDER
        )
        self.setPen(QPen(border, 1.5))
