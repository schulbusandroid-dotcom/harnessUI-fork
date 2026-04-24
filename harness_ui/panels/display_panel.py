"""
ui/panels/display_panel.py — Read-only panel showing display_block output.

Placed in the right dock below the TaskPanel.  Updated via the RunThread
display_updated signal whenever a display block finishes executing.

Modes (controlled by the display block's show_full_json toggle)
---------------------------------------------------------------
  False  — renders the content of the last assistant message only
            (falls back to the last message of any role if none)
  True   — renders the full JSON array of all received messages
"""

from __future__ import annotations
import json

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTextEdit, QFrame,
)
from PyQt6.QtGui import QFont

from harness_core.message import Message


class DisplayPanel(QWidget):
    """Read-only text panel that shows display_block output."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)

        header = QLabel("Display Output")
        header.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.setStyleSheet("color: #ccccdd;")
        layout.addWidget(header)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        self._source_lbl = QLabel("")
        self._source_lbl.setStyleSheet("color: #888899; font-size: 8pt;")
        layout.addWidget(self._source_lbl)

        self._text = QTextEdit()
        self._text.setReadOnly(True)
        self._text.setStyleSheet("""
            QTextEdit {
                background: #12121f;
                color: #ddddee;
                border: 1px solid #44445a;
                border-radius: 3px;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 9pt;
                padding: 4px;
            }
        """)
        layout.addWidget(self._text, stretch=1)

        self.setStyleSheet("background: #1e1e2e;")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_display(
        self,
        block_name: str,
        messages: list[Message],
        show_full_json: bool,
    ) -> None:
        """Render messages from a display block. Called from MainWindow slot."""
        self._source_lbl.setText(f"From: {block_name}")

        if not messages:
            self._text.setPlainText("(no messages received)")
            return

        if show_full_json:
            self._text.setPlainText(json.dumps([m.to_dict() for m in messages], indent=2))
        else:
            target = next(
                (m for m in reversed(messages) if m.role == "assistant"),
                messages[-1],
            )
            self._text.setPlainText(target.content)

    def clear(self) -> None:
        """Reset panel between pipeline loads/runs."""
        self._source_lbl.setText("")
        self._text.setPlainText("")
