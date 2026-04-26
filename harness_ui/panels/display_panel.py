"""
ui/panels/display_panel.py — Read-only panel showing display_block output.

Placed in the right dock below the TaskPanel.  Updated via the RunThread
display_updated signal whenever a display block finishes executing.

Layout
------
  Tab 0 "Current"  — shows the latest batch (live updates from pipeline runs)
  Tab 1 "History"  — browsable list of all past batches

Modes (controlled by the display block's show_full_json toggle)
---------------------------------------------------------------
  False  — renders the content of the last assistant message only
            (falls back to the last message of any role if none)
  True   — renders the full JSON array of all received messages
"""

from __future__ import annotations
import json
from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTextEdit, QFrame,
    QTabWidget, QListWidget, QListWidgetItem, QSplitter,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from harness_core.message import Message


def _render_messages(messages: list[Message], show_full_json: bool) -> str:
    if not messages:
        return "(no messages received)"
    if show_full_json:
        return json.dumps([m.to_dict() for m in messages], indent=2)
    target = next(
        (m for m in reversed(messages) if m.role == "assistant" and m.content),
        messages[-1],
    )
    return target.content or "(no text content — enable Show Full JSON to inspect)"


class DisplayPanel(QWidget):
    """Read-only text panel that shows display_block output with history browsing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._show_full_json: bool = False
        # Single ordered list of (timestamp, messages) batches driving the History tab.
        # Appended by update_display(); replaced wholesale by load_block_history().
        self._history_batches: list[tuple[datetime, list[Message]]] = []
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

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #44445a;
                background: #12121f;
            }
            QTabBar::tab {
                background: #2a2a3e;
                color: #888899;
                border: 1px solid #44445a;
                border-bottom: none;
                padding: 4px 12px;
                font-size: 8pt;
            }
            QTabBar::tab:selected {
                background: #12121f;
                color: #ccccdd;
            }
            QTabBar::tab:hover {
                background: #33334e;
            }
        """)
        layout.addWidget(self._tabs, stretch=1)

        # ── Tab 0: Current ─────────────────────────────────────────────
        current_tab = QWidget()
        current_tab.setStyleSheet("background: #12121f;")
        ct_layout = QVBoxLayout(current_tab)
        ct_layout.setContentsMargins(0, 0, 0, 0)

        self._current_text = QTextEdit()
        self._current_text.setReadOnly(True)
        self._current_text.setStyleSheet(self._text_style())
        ct_layout.addWidget(self._current_text)

        self._tabs.addTab(current_tab, "Current")

        # ── Tab 1: History ─────────────────────────────────────────────
        history_tab = QWidget()
        history_tab.setStyleSheet("background: #12121f;")
        ht_layout = QVBoxLayout(history_tab)
        ht_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setStyleSheet(
            "QSplitter::handle { background: #333344; height: 3px; }"
        )

        self._history_list = QListWidget()
        self._history_list.setStyleSheet("""
            QListWidget {
                background: #1a1a2e;
                color: #ccccdd;
                border: none;
                font-size: 8pt;
            }
            QListWidget::item {
                padding: 4px 6px;
                border-bottom: 1px solid #2a2a3e;
            }
            QListWidget::item:selected {
                background: #33336e;
                color: #ffffff;
            }
            QListWidget::item:hover { background: #2a2a4e; }
        """)
        self._history_list.currentRowChanged.connect(self._on_history_row_changed)

        self._history_text = QTextEdit()
        self._history_text.setReadOnly(True)
        self._history_text.setStyleSheet(self._text_style())

        splitter.addWidget(self._history_list)
        splitter.addWidget(self._history_text)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        ht_layout.addWidget(splitter)
        self._tabs.addTab(history_tab, "History")

        self.setStyleSheet("background: #1e1e2e;")

    # ------------------------------------------------------------------
    # Public API — live updates from pipeline runs
    # ------------------------------------------------------------------

    def update_display(
        self,
        block_name: str,
        messages: list[Message],
        show_full_json: bool,
    ) -> None:
        """Render the latest batch. Called from MainWindow when a Display Block runs."""
        self._show_full_json = show_full_json
        self._source_lbl.setText(f"From: {block_name}")

        # Update Current tab
        self._current_text.setPlainText(_render_messages(messages, show_full_json))

        # Append to history and update History tab list
        batch: tuple[datetime, list[Message]] = (datetime.now(), list(messages))
        self._history_batches.append(batch)
        self._append_history_list_item(len(self._history_batches) - 1, batch[0], batch[1])

    # ------------------------------------------------------------------
    # Public API — canvas block selection
    # ------------------------------------------------------------------

    def load_block_history(
        self,
        block,            # DisplayBlock — avoid circular import
        show_full_json: bool,
    ) -> None:
        """Load all accumulated history from a selected DisplayBlock."""
        self._show_full_json = show_full_json
        self._source_lbl.setText(f"From: {block.name}")

        history = block.get_message_history()  # list[tuple[datetime, list[Message]]]
        self._history_batches = list(history)

        self._rebuild_history_list()

        if self._history_batches:
            last = len(self._history_batches) - 1
            self._history_list.setCurrentRow(last)
            self.load_history_batch(last)
        else:
            self._history_text.setPlainText("(no history recorded for this block)")

        self._tabs.setCurrentIndex(1)

    def clear_history_display(self) -> None:
        """Reset the History tab. Called on new/load pipeline."""
        self._history_batches = []
        self._history_list.clear()
        self._history_text.setPlainText("")

    def clear(self) -> None:
        """Reset the full panel (pipeline load / new pipeline)."""
        self._source_lbl.setText("")
        self._current_text.setPlainText("")
        self.clear_history_display()
        self._tabs.setCurrentIndex(0)

    # ------------------------------------------------------------------
    # History navigation
    # ------------------------------------------------------------------

    def load_history_batch(self, batch_index: int) -> None:
        """Render the batch at batch_index into the History tab text area."""
        if batch_index < 0 or batch_index >= len(self._history_batches):
            return
        _, messages = self._history_batches[batch_index]
        self._history_text.setPlainText(_render_messages(messages, self._show_full_json))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_history_row_changed(self, row: int) -> None:
        if row >= 0:
            self.load_history_batch(row)

    def _append_history_list_item(
        self,
        index: int,
        ts: datetime,
        messages: list[Message],
    ) -> None:
        item = self._make_list_item(index, ts, messages)
        self._history_list.addItem(item)

    def _rebuild_history_list(self) -> None:
        self._history_list.blockSignals(True)
        self._history_list.clear()
        for i, (ts, msgs) in enumerate(self._history_batches):
            self._history_list.addItem(self._make_list_item(i, ts, msgs))
        self._history_list.blockSignals(False)
        # Explicitly deselect so the next setCurrentRow always transitions from -1
        # and reliably emits currentRowChanged regardless of Qt's internal state.
        self._history_list.setCurrentRow(-1)
        self._history_text.setPlainText("")

    def _make_list_item(
        self,
        index: int,
        ts: datetime,
        messages: list[Message],
    ) -> QListWidgetItem:
        ts_str = ts.strftime("%H:%M:%S")
        count = len(messages)
        preview = ""
        if messages:
            raw = (messages[0].content or "").replace("\n", " ")
            preview = raw[:48] + "…" if len(raw) > 48 else raw
        label = f"[{ts_str}]  {count} msg{'s' if count != 1 else ''}   {preview}"
        item = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, index)
        return item

    def _text_style(self) -> str:
        return """
            QTextEdit {
                background: #12121f;
                color: #ddddee;
                border: none;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 9pt;
                padding: 4px;
            }
        """
