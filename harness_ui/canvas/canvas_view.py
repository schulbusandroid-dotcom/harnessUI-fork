"""
ui/canvas/canvas_view.py — Scrollable, zoomable viewport for the canvas.

Controls
--------
  Middle mouse / Space+drag  — pan
  Mouse wheel                — zoom 25%–400%
  Ctrl+A                     — select all
  Ctrl+Z / Ctrl+Shift+Z      — undo / redo
  Ctrl+D                     — duplicate selected block
  Delete                     — remove selected items
  Escape                     — cancel pipe drawing
"""

from __future__ import annotations
from PyQt6.QtWidgets import QGraphicsView
from PyQt6.QtCore import Qt, QPointF
from PyQt6.QtGui import QPainter, QWheelEvent, QKeyEvent, QMouseEvent

ZOOM_MIN  = 0.25
ZOOM_MAX  = 4.0
ZOOM_STEP = 1.15


class CanvasView(QGraphicsView):
    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self._scene      = scene
        self._zoom       = 1.0
        self._panning    = False
        self._pan_start  = QPointF()
        self._space_held = False

        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    # ------------------------------------------------------------------
    # Zoom
    # ------------------------------------------------------------------

    def _apply_zoom(self, factor: float) -> None:
        new_zoom = max(ZOOM_MIN, min(ZOOM_MAX, self._zoom * factor))
        actual   = new_zoom / self._zoom
        self._zoom = new_zoom
        self.scale(actual, actual)

    def zoom_in(self)    -> None: self._apply_zoom(ZOOM_STEP)
    def zoom_out(self)   -> None: self._apply_zoom(1.0 / ZOOM_STEP)
    def reset_zoom(self) -> None:
        self.resetTransform()
        self._zoom = 1.0

    def scene_pos_to_canonical(self, scene_pos: QPointF) -> QPointF:
        """Convert scene coordinates to canonical (unzoomed) coordinates."""
        return QPointF(scene_pos.x() / self._zoom, scene_pos.y() / self._zoom)

    def canonical_pos_to_scene(self, canonical_pos: QPointF) -> QPointF:
        """Convert canonical coordinates to scene coordinates."""
        return QPointF(canonical_pos.x() * self._zoom, canonical_pos.y() * self._zoom)

    def wheelEvent(self, event: QWheelEvent) -> None:
        d = event.angleDelta().y()
        if d > 0:   self.zoom_in()
        elif d < 0: self.zoom_out()

    # ------------------------------------------------------------------
    # Pan
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            self._space_held and event.button() == Qt.MouseButton.LeftButton
        ):
            self._panning   = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            from harness_ui.canvas.node_item import NodeItem
            scene_pos = self.mapToScene(event.position().toPoint())
            item = self._scene.itemAt(scene_pos, self.transform())

            if self._scene._drawing:
                # Finish on input node, cancel on anything else.
                if isinstance(item, NodeItem):
                    self._scene.finish_pipe_draw(item)
                else:
                    self._scene.cancel_pipe_draw()
                self.setCursor(Qt.CursorShape.ArrowCursor)
                event.accept()
                return

            if isinstance(item, NodeItem) and item.kind == "output":
                # Begin drawing; do NOT call super() so BlockItem won't drag.
                self._scene.begin_pipe_draw(item)
                self.setCursor(Qt.CursorShape.CrossCursor)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton
        ):
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key  = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)

        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.OpenHandCursor)

        elif ctrl and key == Qt.Key.Key_A:
            self._scene.selectAll()

        elif ctrl and key == Qt.Key.Key_Z:
            stack = getattr(self._scene, "command_stack", None)
            if stack:
                stack.undo()

        elif ctrl and (
            key == Qt.Key.Key_Y or
            (key == Qt.Key.Key_Z and mods & Qt.KeyboardModifier.ShiftModifier)
        ):
            stack = getattr(self._scene, "command_stack", None)
            if stack:
                stack.redo()

        elif ctrl and key == Qt.Key.Key_D:
            from harness_ui.canvas.block_item import BlockItem
            selected = [i for i in self._scene.selectedItems()
                        if isinstance(i, BlockItem)]
            if selected:
                self._scene.duplicate_block(selected[0].block_id)

        elif key == Qt.Key.Key_Delete:
            self._scene.delete_selected()

        elif key == Qt.Key.Key_Escape:
            self._scene.cancel_pipe_draw()
            self.setCursor(Qt.CursorShape.ArrowCursor)

        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._panning    = False
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            super().keyReleaseEvent(event)
