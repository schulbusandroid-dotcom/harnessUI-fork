"""
ui/panels/task_panel.py — Right-side run controls and live status panel.

Shows one row per block with a coloured status symbol. Provides Run,
Stop, and Resume buttons. Wired to RunThread signals by MainWindow.

Button state machine
--------------------
  Idle (valid)     Run=enabled  Stop=hidden   Resume=hidden
  Idle + task file Run=enabled  Stop=hidden   Resume=visible
  Running          Run=disabled Stop=visible  Resume=hidden
  Finished         Run=enabled  Stop=hidden   Resume=hidden
"""

from __future__ import annotations
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QScrollArea,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

STATUS_COLOURS = {
    "pending": "#555566",
    "running": "#f39c12",
    "done":    "#27ae60",
    "failed":  "#c0392b",
    "skipped": "#444455",
}
STATUS_SYMBOLS = {
    "pending": "·",
    "running": "▶",
    "done":    "✓",
    "failed":  "✗",
    "skipped": "⊘",
}

BTN_RUN_STYLE = """
    QPushButton {
        background: #27ae60; color: white; border: none;
        border-radius: 4px; font-size: 10pt; font-weight: bold;
    }
    QPushButton:hover   { background: #2ecc71; }
    QPushButton:pressed { background: #1e8449; }
    QPushButton:disabled { background: #2a2a3e; color: #555566; }
"""
BTN_STOP_STYLE = """
    QPushButton {
        background: #c0392b; color: white; border: none;
        border-radius: 4px; font-size: 10pt; font-weight: bold;
    }
    QPushButton:hover   { background: #e74c3c; }
    QPushButton:pressed { background: #922b21; }
"""
BTN_RESUME_STYLE = """
    QPushButton {
        background: #2980b9; color: white; border: none;
        border-radius: 4px; font-size: 9pt; font-weight: bold;
    }
    QPushButton:hover   { background: #3498db; }
    QPushButton:pressed { background: #1a5276; }
"""
BTN_PAUSE_RESUME_STYLE = """
    QPushButton {
        background: #f39c12; color: white; border: none;
        border-radius: 4px; font-size: 9pt; font-weight: bold;
    }
    QPushButton:hover   { background: #f1c40f; }
    QPushButton:pressed { background: #d68910; }
"""
BTN_PAUSE_STYLE = """
    QPushButton {
        background: #d68910; color: white; border: none;
        border-radius: 4px; font-size: 9pt; font-weight: bold;
    }
    QPushButton:hover   { background: #f39c12; }
    QPushButton:pressed { background: #b7770d; }
"""
BTN_STEP_STYLE = """
    QPushButton {
        background: #16a085; color: white; border: none;
        border-radius: 4px; font-size: 9pt; font-weight: bold;
    }
    QPushButton:hover   { background: #1abc9c; }
    QPushButton:pressed { background: #0e6655; }
"""


class TaskPanel(QWidget):
    """
    Right-dock panel: block status list + run controls.

    Public methods called by MainWindow
    ------------------------------------
    init_blocks(blocks)           — populate list before a run
    update_block_status(...)      — update one row (from RunThread signal)
    on_run_started()              — switch to "running" UI state
    on_run_finished(success, summary) — switch back to "idle" UI state
    show_resume_button(show)      — show/hide the Resume button
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._status_rows: dict[str, QLabel] = {}
        self._done_count = 0
        self._total_count = 0
        self._setup_ui()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)

        # Header
        header = QLabel("Run Status")
        header.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.setStyleSheet("color: #ccccdd;")
        layout.addWidget(header)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        # Scrollable status list
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
        )
        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch()
        self._scroll.setWidget(self._list_widget)
        layout.addWidget(self._scroll, stretch=1)

        # Progress label
        self._progress_lbl = QLabel("")
        self._progress_lbl.setStyleSheet("color: #666677; font-size: 8pt;")
        self._progress_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._progress_lbl)

        # Error detail label
        self._error_lbl = QLabel("")
        self._error_lbl.setWordWrap(True)
        self._error_lbl.setStyleSheet(
            "color: #e74c3c; font-size: 8pt; padding: 4px;"
            "background: #2a1a1a; border-radius: 3px;"
        )
        self._error_lbl.hide()
        layout.addWidget(self._error_lbl)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #44445a;")
        layout.addWidget(sep2)

        # Resume button (hidden by default — shown when a task file exists)
        self.resume_btn = QPushButton("↩  Resume Last Run")
        self.resume_btn.setFixedHeight(32)
        self.resume_btn.setStyleSheet(BTN_RESUME_STYLE)
        self.resume_btn.hide()
        layout.addWidget(self.resume_btn)

        # Pause-resume button (hidden by default — shown when a pause_block is reached)
        self.pause_resume_btn = QPushButton("▶  Resume")
        self.pause_resume_btn.setFixedHeight(32)
        self.pause_resume_btn.setStyleSheet(BTN_PAUSE_RESUME_STYLE)
        self.pause_resume_btn.hide()
        layout.addWidget(self.pause_resume_btn)

        # Run Step button (shown in idle and step-paused state)
        self.step_btn = QPushButton("⏭  Run Step")
        self.step_btn.setFixedHeight(32)
        self.step_btn.setStyleSheet(BTN_STEP_STYLE)
        layout.addWidget(self.step_btn)

        # Pause button (shown while running continuously)
        self.pause_btn = QPushButton("⏸  Pause")
        self.pause_btn.setFixedHeight(32)
        self.pause_btn.setStyleSheet(BTN_PAUSE_STYLE)
        self.pause_btn.hide()
        layout.addWidget(self.pause_btn)

        # Stop button (shown while running or step-paused)
        self.stop_btn = QPushButton("■  Stop")
        self.stop_btn.setFixedHeight(32)
        self.stop_btn.setStyleSheet(BTN_STOP_STYLE)
        self.stop_btn.hide()
        layout.addWidget(self.stop_btn)

        # Play button (shown in idle and step-paused state)
        self.run_btn = QPushButton("▶  Play")
        self.run_btn.setFixedHeight(36)
        self.run_btn.setStyleSheet(BTN_RUN_STYLE)
        layout.addWidget(self.run_btn)

        self.setStyleSheet("background: #1e1e2e;")

    # ------------------------------------------------------------------
    # Public API — called by MainWindow
    # ------------------------------------------------------------------

    def init_blocks(self, blocks: dict[str, str]) -> None:
        """
        Populate the status list.
        blocks: dict[block_id -> block_name] in execution order.
        """
        # Clear existing rows
        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self._status_rows.clear()
        self._error_lbl.hide()
        self._error_lbl.setText("")

        self._total_count = len(blocks)
        self._done_count  = 0

        for block_id, name in blocks.items():
            row = self._make_row(block_id, name, "pending")
            self._list_layout.addWidget(row)
        self._list_layout.addStretch()
        self._update_progress()

    def update_block_status(
        self,
        block_id: str,
        status: str,
        error: str = "",
    ) -> None:
        """Update one row. Connected to RunThread.status_changed signal."""
        lbl = self._status_rows.get(block_id)
        if lbl is None:
            return

        colour = STATUS_COLOURS.get(status, "#555566")
        symbol = STATUS_SYMBOLS.get(status, "·")
        name   = lbl.property("block_name") or "?"

        if error:
            short_err = error[:50] + "…" if len(error) > 50 else error
            lbl.setText(
                f"<span style='color:{colour};'>{symbol}</span>"
                f"  {name}"
                f"  <span style='color:#e74c3c; font-size:8pt;'>{short_err}</span>"
            )
            self._error_lbl.setText(f"Last error: {error}")
            self._error_lbl.show()
        else:
            lbl.setText(
                f"<span style='color:{colour};'>{symbol}</span>  {name}"
            )

        if status == "done":
            self._done_count += 1
        self._update_progress()

    def on_run_started(self) -> None:
        """Switch UI to running state."""
        self._done_count = 0
        self._error_lbl.hide()
        self.resume_btn.hide()
        self.pause_resume_btn.hide()
        self.run_btn.hide()
        self.step_btn.hide()
        self.stop_btn.show()
        self.pause_btn.show()
        self._update_progress()

    def on_step_paused(self) -> None:
        """Switch UI to step-paused state (gated before a block)."""
        self.pause_btn.hide()
        self.stop_btn.show()
        self.step_btn.show()
        self.run_btn.show()

    def on_run_finished(self, success: bool, summary: dict) -> None:
        """Switch UI back to idle state."""
        self.pause_resume_btn.hide()
        self.pause_btn.hide()
        self.stop_btn.hide()
        self.run_btn.setText("▶  Play")
        self.run_btn.setStyleSheet(BTN_RUN_STYLE)
        self.run_btn.show()
        self.run_btn.setEnabled(True)
        self.step_btn.show()

        done    = summary.get("done", 0)
        failed  = summary.get("failed", 0)
        skipped = summary.get("skipped", 0)

        if success:
            self._progress_lbl.setText(f"✓ All {done} blocks completed")
            self._progress_lbl.setStyleSheet("color: #27ae60; font-size: 8pt;")
        else:
            parts = []
            if failed:  parts.append(f"{failed} failed")
            if skipped: parts.append(f"{skipped} skipped")
            self._progress_lbl.setText("⚠  " + ", ".join(parts))
            self._progress_lbl.setStyleSheet("color: #e74c3c; font-size: 8pt;")

    def show_resume_button(self, show: bool) -> None:
        """Show or hide the Resume button."""
        if show:
            self.resume_btn.show()
        else:
            self.resume_btn.hide()

    def show_pause_resume_button(self, show: bool) -> None:
        """Show or hide the in-pipeline pause Resume button."""
        if show:
            self.pause_resume_btn.show()
        else:
            self.pause_resume_btn.hide()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _make_row(self, block_id: str, name: str, status: str) -> QLabel:
        colour = STATUS_COLOURS.get(status, "#555566")
        symbol = STATUS_SYMBOLS.get(status, "·")
        lbl = QLabel(f"<span style='color:{colour};'>{symbol}</span>  {name}")
        lbl.setProperty("block_name", name)
        lbl.setStyleSheet("color: #bbbbcc; font-size: 9pt; padding: 2px 0;")
        lbl.setTextFormat(Qt.TextFormat.RichText)
        self._status_rows[block_id] = lbl
        return lbl

    def _update_progress(self) -> None:
        if self._total_count == 0:
            self._progress_lbl.setText("")
            return
        self._progress_lbl.setText(
            f"{self._done_count} / {self._total_count} done"
        )
        self._progress_lbl.setStyleSheet("color: #666677; font-size: 8pt;")
