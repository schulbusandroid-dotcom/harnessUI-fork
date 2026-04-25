"""
ui/panels/block_sidebar.py — Left panel listing block types to place on the canvas.

Shown when no block is selected on the canvas. Each button drops a new
block of that type at the centre of the current viewport.

Block type display names and descriptions shown on the buttons:

  user_input   User Input      "Start of pipeline — provides text"
  agent        Agent           "Calls LM Studio with a system prompt"
  splitter     Splitter        "Duplicates input to multiple outputs"
  combine      Combine         "Merges multiple inputs into one"
"""

from __future__ import annotations
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QColor

import harness_core.block_registry as registry
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock

# Human-readable metadata for each built-in block type
BLOCK_META: dict[str, dict] = {
    "user_input": {
        "label":  "User Input",
        "desc":   "Start of pipeline — provides text",
        "colour": "#9b59b6",
    },
    "agent": {
        "label":  "Agent",
        "desc":   "Calls LM Studio with a prompt",
        "colour": "#2980b9",
    },
    "splitter": {
        "label":  "Splitter",
        "desc":   "Duplicates input to N outputs",
        "colour": "#e67e22",
    },
    "combine": {
        "label":  "Combine",
        "desc":   "Merges N inputs into one",
        "colour": "#27ae60",
    },
    "display": {
        "label":  "Display",
        "desc":   "Shows received messages in the output panel",
        "colour": "#16a085",
    },
    "start": {
        "label":  "Start",
        "desc":   "Emits a trigger impulse to begin the pipeline",
        "colour": "#2ecc71",
    },
    "pause": {
        "label":  "Pause",
        "desc":   "Halts pipeline until the user clicks Resume",
        "colour": "#f39c12",
    },
    "stop": {
        "label":  "Stop",
        "desc":   "Terminates pipeline execution immediately",
        "colour": "#c0392b",
    },
    "decider": {
        "label":  "Decider",
        "desc":   "Agent decides which of two paths to take",
        "colour": "#8e44ad",
    },
}


class BlockSidebar(QWidget):
    """
    A narrow panel with one button per registered block type.

    Clicking a button calls add_block_callback(block_type_string)
    which is provided by MainWindow and calls canvas_scene.add_block().
    """

    def __init__(self, add_block_callback, parent=None):
        super().__init__(parent)
        self._callback = add_block_callback
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)

        # Header
        header = QLabel("Blocks")
        header.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.setStyleSheet("color: #ccccdd;")
        layout.addWidget(header)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        # One button per block type
        for block_type in registry.all_types():
            btn = self._make_button(block_type)
            if btn:
                layout.addWidget(btn)

        layout.addStretch()

        self.setStyleSheet("background: #1e1e2e;")
        self.setMinimumWidth(160)

    def _make_button(self, block_type: str) -> QPushButton | None:
        meta = BLOCK_META.get(block_type)
        if meta is None:
            # Unknown / custom block type — generic button
            meta = {
                "label":  block_type,
                "desc":   "",
                "colour": "#555566",
            }

        btn = QPushButton(meta["label"])
        btn.setToolTip(meta["desc"])
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setFixedHeight(44)
        colour = meta["colour"]
        btn.setStyleSheet(f"""
            QPushButton {{
                background: #2a2a3e;
                color: #ddddee;
                border: 1px solid #44445a;
                border-left: 3px solid {colour};
                border-radius: 4px;
                padding: 4px 8px;
                text-align: left;
                font-size: 9pt;
            }}
            QPushButton:hover {{
                background: #33334e;
                border-left: 3px solid {colour};
            }}
            QPushButton:pressed {{
                background: {colour}55;
            }}
        """)

        # Capture block_type in closure
        bt = block_type
        btn.clicked.connect(lambda _, b=bt: self._callback(b))
        return btn

    def refresh(self) -> None:
        """Rebuild buttons — call if new block types are registered at runtime."""
        # Clear layout and rebuild
        layout = self.layout()
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self._setup_ui()
