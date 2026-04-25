"""
ui/main_window.py — Top-level application window.

Owns and wires together:
  - CanvasScene + CanvasView (centre)
  - CommandStack (undo/redo history)
  - BlockSidebar / BlockEditorPanel (left dock, stacked)
  - TaskPanel with Run / Stop / Resume (right dock)
  - Toolbar: New, Save, Load, Rename, Undo, Redo, Settings
  - Settings instance
  - RunThread lifecycle (start, stop, resume, finished, error)
"""

from __future__ import annotations
import os
import threading

from PyQt6.QtWidgets import (
    QMainWindow, QDockWidget, QToolBar,
    QInputDialog, QMessageBox, QStackedWidget, QSplitter,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence

from harness_data.settings import Settings
from harness_data import pipeline_store as store
from harness_core.pipeline import Pipeline
from harness_core.runner import PipelineRunner, RunnerError
from harness_core.run_thread import RunThread
from harness_core.task_manager import TaskManager
from harness_core.commands import CommandStack
from harness_core.graph import validate_pipeline
import harness_core.block_registry as registry

from harness_ui.canvas.canvas_scene import CanvasScene
from harness_ui.canvas.canvas_view import CanvasView
from harness_ui.panels.block_sidebar import BlockSidebar
from harness_ui.panels.block_editor import BlockEditorPanel
from harness_ui.panels.task_panel import TaskPanel
from harness_ui.panels.display_panel import DisplayPanel
from harness_ui.panels.settings_dialog import SettingsDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings       = Settings.load()
        self._pipeline      = Pipeline(name="Untitled")
        self._run_thread: RunThread | None = None
        self._stop_event: threading.Event | None = None
        self._running       = False

        self.setWindowTitle("Agent Harness — Untitled")
        self.resize(1400, 860)
        self._apply_theme()

        # ── Command stack ─────────────────────────────────────────────
        self.command_stack = CommandStack(max_depth=50)

        # ── Canvas ────────────────────────────────────────────────────
        self.scene = CanvasScene(self._pipeline)
        self.scene.command_stack = self.command_stack
        self.canvas_view = CanvasView(self.scene)
        self.setCentralWidget(self.canvas_view)

        # ── Left dock — sidebar (default) ↔ block editor ──────────────
        self._left_stack  = QStackedWidget()
        self.block_sidebar = BlockSidebar(self._on_add_block_requested)
        self.block_editor  = BlockEditorPanel()
        self._left_stack.addWidget(self.block_sidebar)   # 0
        self._left_stack.addWidget(self.block_editor)    # 1

        left_dock = QDockWidget("Blocks", self)
        left_dock.setWidget(self._left_stack)
        left_dock.setMinimumWidth(180)
        left_dock.setMaximumWidth(260)
        left_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QDockWidget.DockWidgetFeature.DockWidgetFloatable,
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, left_dock)

        # ── Right dock — task / run panel + display output ────────────
        self.task_panel    = TaskPanel()
        self.display_panel = DisplayPanel()

        right_splitter = QSplitter(Qt.Orientation.Vertical)
        right_splitter.addWidget(self.task_panel)
        right_splitter.addWidget(self.display_panel)
        right_splitter.setStretchFactor(0, 1)
        right_splitter.setStretchFactor(1, 1)
        right_splitter.setStyleSheet(
            "QSplitter::handle { background: #333344; height: 4px; }"
        )

        right_dock = QDockWidget("Run", self)
        right_dock.setWidget(right_splitter)
        right_dock.setMinimumWidth(220)
        right_dock.setMaximumWidth(380)
        right_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QDockWidget.DockWidgetFeature.DockWidgetFloatable,
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, right_dock)

        # ── Toolbar ───────────────────────────────────────────────────
        self._build_toolbar()

        # ── Status bar ────────────────────────────────────────────────
        self.statusBar().showMessage("Ready")
        self.statusBar().setStyleSheet(
            "color: #888899; background: #1a1a2e;"
        )

        # ── Signals ───────────────────────────────────────────────────
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.scene.display_block_selected.connect(self._on_display_block_selected)
        self.task_panel.run_btn.clicked.connect(self._on_play_requested)
        self.task_panel.stop_btn.clicked.connect(self._on_stop_requested)
        self.task_panel.pause_btn.clicked.connect(self._on_pause_requested)
        self.task_panel.step_btn.clicked.connect(self._on_step_requested)
        self.task_panel.resume_btn.clicked.connect(self._on_resume_requested)
        self.task_panel.pause_resume_btn.clicked.connect(self._on_pause_resume_clicked)

        # ── Startup: check for incomplete task ────────────────────────
        self._check_resume_available()

    # ------------------------------------------------------------------
    # Toolbar
    # ------------------------------------------------------------------

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setStyleSheet("""
            QToolBar {
                background: #1e1e2e;
                border-bottom: 1px solid #333;
                spacing: 4px; padding: 4px;
            }
            QToolButton {
                color: #ccccdd; background: #2a2a3e;
                border: 1px solid #44445a; border-radius: 4px;
                padding: 4px 10px; font-size: 9pt;
            }
            QToolButton:hover   { background: #33334e; }
            QToolButton:pressed { background: #555577; }
            QToolButton:disabled { color: #444455; background: #1e1e2e; }
        """)
        self.addToolBar(tb)

        def act(label, shortcut, slot, tip=""):
            a = QAction(label, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(tip or label)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("New",    "Ctrl+N", self.new_pipeline,   "New pipeline")
        act("Save",   "Ctrl+S", self.save_pipeline,  "Save pipeline")
        act("Load",   "Ctrl+O", self.load_pipeline,  "Load pipeline")
        act("Rename", "",       self.rename_pipeline, "Rename pipeline")
        tb.addSeparator()
        self._undo_action = act("Undo", "Ctrl+Z", self._on_undo, "Undo")
        self._redo_action = act("Redo", "Ctrl+Shift+Z", self._on_redo, "Redo")
        self._undo_action.setEnabled(False)
        self._redo_action.setEnabled(False)
        tb.addSeparator()
        act("Settings…", "", self._open_settings, "Application settings")

    # ------------------------------------------------------------------
    # Pipeline operations
    # ------------------------------------------------------------------

    def new_pipeline(self) -> None:
        if self._running:
            return
        name, ok = QInputDialog.getText(
            self, "New Pipeline", "Pipeline name:", text="Untitled"
        )
        if not ok or not name.strip():
            return
        self._pipeline = Pipeline(name=name.strip())
        self.scene.load_pipeline(self._pipeline)
        self.command_stack.clear()
        self._update_undo_redo()
        self._update_title()
        self.display_panel.clear()
        self.statusBar().showMessage(
            f"New pipeline '{self._pipeline.name}' created.",
        )

    def save_pipeline(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Save Pipeline", "Save name:", text=self._pipeline.name
        )
        if not ok or not name.strip():
            return
        self._pipeline.name = name.strip()
        self.scene.sync_positions()
        path = store.save(self._pipeline)
        self._update_title()
        self.statusBar().showMessage(f"Saved to {os.path.basename(path)}")

    def load_pipeline(self) -> None:
        if self._running:
            return
        pipelines = store.list_pipelines()
        if not pipelines:
            QMessageBox.information(
                self, "Load Pipeline", "No saved pipelines found."
            )
            return
        names = [p["name"] for p in pipelines]
        choice, ok = QInputDialog.getItem(
            self, "Load Pipeline", "Select a pipeline:", names, 0, False
        )
        if not ok:
            return
        idx = names.index(choice)
        pid = pipelines[idx]["pipeline_id"]
        try:
            loaded = store.load(pid)
        except FileNotFoundError:
            QMessageBox.warning(self, "Load Failed", "Pipeline file not found.")
            return
        self._pipeline = loaded
        self.scene.load_pipeline(self._pipeline)
        self.command_stack.clear()
        self._update_undo_redo()
        self._update_title()
        self.display_panel.clear()
        self.statusBar().showMessage(
            f"Loaded pipeline '{self._pipeline.name}'."
        )
        self._check_resume_available()

    def rename_pipeline(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Rename Pipeline", "New name:", text=self._pipeline.name
        )
        if ok and name.strip():
            self._pipeline.name = name.strip()
            self._update_title()

    def _update_title(self) -> None:
        self.setWindowTitle(f"Agent Harness — {self._pipeline.name}")

    # ------------------------------------------------------------------
    # Undo / Redo
    # ------------------------------------------------------------------

    def _on_undo(self) -> None:
        self.command_stack.undo()
        self._update_undo_redo()

    def _on_redo(self) -> None:
        self.command_stack.redo()
        self._update_undo_redo()

    def _update_undo_redo(self) -> None:
        self._undo_action.setEnabled(self.command_stack.can_undo())
        self._redo_action.setEnabled(self.command_stack.can_redo())

    # ------------------------------------------------------------------
    # Block sidebar → scene
    # ------------------------------------------------------------------

    def _on_add_block_requested(self, block_type: str) -> None:
        block = registry.instantiate(block_type)
        centre = self.canvas_view.mapToScene(
            self.canvas_view.viewport().rect().center()
        )
        block.canvas_x = centre.x() - 90
        block.canvas_y = centre.y() - 40
        self.scene.add_block_undoable(block)
        self._update_undo_redo()
        self.statusBar().showMessage(f"Added {block_type} block.")

    # ------------------------------------------------------------------
    # Selection → block editor
    # ------------------------------------------------------------------

    def _on_selection_changed(self) -> None:
        from harness_ui.canvas.block_item import BlockItem
        selected = [i for i in self.scene.selectedItems()
                    if isinstance(i, BlockItem)]
        if selected:
            self.block_editor.load_block(selected[0].block, self.scene)
            self._left_stack.setCurrentIndex(1)
            # Clear history view when switching away from a Display Block
            if selected[0].block.BLOCK_TYPE != "display":
                self.display_panel.clear_history_display()
        else:
            self.block_editor.clear()
            self._left_stack.setCurrentIndex(0)
            self.display_panel.clear_history_display()

    def _on_display_block_selected(self, block_id: str, block) -> None:
        """Show accumulated history when a Display Block is selected on canvas."""
        from harness_core.blocks.display_block import DisplayBlock
        if not isinstance(block, DisplayBlock):
            return
        self.display_panel.load_block_history(block, block.show_full_json)
        self.statusBar().showMessage(
            f"Showing history for Display Block '{block.name}'  "
            f"({block.get_history_size()} batch{'es' if block.get_history_size() != 1 else ''})"
        )

    # ------------------------------------------------------------------
    # Play / Pause / Step / Stop controls
    # ------------------------------------------------------------------

    def _on_play_requested(self) -> None:
        """Start the pipeline continuously, or resume from step-paused state."""
        if self._running:
            if self._run_thread:
                self._run_thread.resume_continuous()
            self.task_panel.on_run_started()
            self.statusBar().showMessage(f"Resuming pipeline '{self._pipeline.name}'…")
            return
        errors = validate_pipeline(self._pipeline)
        if errors:
            QMessageBox.warning(
                self, "Cannot Run Pipeline",
                "Pipeline has errors:\n\n" + "\n".join(f"• {e}" for e in errors),
            )
            return
        self._start_run(resume=False, step_mode=False)

    def _on_stop_requested(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        if self._run_thread:
            self._run_thread.resume_continuous()  # unblock any gate so stop propagates
        self.statusBar().showMessage("Stop requested — finishing current block…")

    def _on_pause_requested(self) -> None:
        """Activate step mode — pipeline will gate before the next block."""
        if self._run_thread:
            self._run_thread.pause()
        self.statusBar().showMessage("Pause requested — will stop before next block…")

    def _on_step_requested(self) -> None:
        """Run exactly one block, then re-gate. Starts the pipeline if idle."""
        if self._running:
            if self._run_thread:
                self._run_thread.step()
            return
        errors = validate_pipeline(self._pipeline)
        if errors:
            QMessageBox.warning(
                self, "Cannot Run Pipeline",
                "Pipeline has errors:\n\n" + "\n".join(f"• {e}" for e in errors),
            )
            return
        self._start_run(resume=False, step_mode=True)

    def _on_resume_requested(self) -> None:
        errors = validate_pipeline(self._pipeline)
        if errors:
            QMessageBox.warning(
                self, "Cannot Resume",
                "Pipeline has errors:\n\n" + "\n".join(f"• {e}" for e in errors),
            )
            return
        self._start_run(resume=True)

    def _start_run(self, resume: bool = False, step_mode: bool = False) -> None:
        """Build runner + thread and start execution."""
        self.scene.sync_positions()
        self.scene.reset_block_statuses()

        self._stop_event = threading.Event()

        tm = TaskManager(
            pipeline_id=self._pipeline.pipeline_id,
            pipeline_name=self._pipeline.name,
        )
        # If resuming, load existing task state from disk
        if resume:
            saved_tm = TaskManager.load(self._pipeline.pipeline_id)
            if saved_tm:
                tm = saved_tm

        runner = PipelineRunner(
            pipeline       =self._pipeline,
            max_retries    =self.settings.max_retries,
            retry_delay    =self.settings.retry_delay,
            stop_on_failure=self.settings.stop_on_failure,
            task_manager   =tm,
            stop_event     =self._stop_event,
            resume         =resume,
        )

        # Populate the task panel list (execution order)
        from harness_core.graph import topological_sort
        try:
            order = topological_sort(self._pipeline)
        except Exception:
            order = list(self._pipeline.blocks.keys())

        block_names = {
            bid: self._pipeline.blocks[bid].name
            for bid in order
            if bid in self._pipeline.blocks
        }
        self.task_panel.init_blocks(block_names)
        self.task_panel.on_run_started()

        self._run_thread = RunThread(runner)
        self._run_thread.status_changed.connect(self._on_block_status_changed)
        self._run_thread.run_finished.connect(self._on_run_finished)
        self._run_thread.run_error.connect(self._on_run_error)
        self._run_thread.display_updated.connect(self._on_display_updated)
        self._run_thread.input_required.connect(self._on_input_required)
        self._run_thread.pause_required.connect(self._on_pipeline_paused)
        self._run_thread.step_paused.connect(self._on_step_paused)
        self._run_thread.permission_required.connect(self._on_permission_required)

        if step_mode:
            self._run_thread.pause()

        self._running = True
        self.task_panel.show_resume_button(False)
        self._run_thread.start()
        self.statusBar().showMessage(
            f"{'Resuming' if resume else 'Running'} pipeline '{self._pipeline.name}'…"
        )

    # ------------------------------------------------------------------
    # Runner callbacks (called via Qt signals — safe on main thread)
    # ------------------------------------------------------------------

    def _on_block_status_changed(
        self, block_id: str, status: str, error: str
    ) -> None:
        self.task_panel.update_block_status(block_id, status, error or None)
        self.scene.set_block_status(block_id, status)

    def _on_run_finished(self, success: bool) -> None:
        self._running = False
        runner = self._run_thread._runner if self._run_thread else None
        summary = runner.task_manager.summary() if runner else {}
        self.task_panel.on_run_finished(success, summary)

        if success:
            self.statusBar().showMessage("Pipeline finished successfully.")
            self.task_panel.show_resume_button(False)
        else:
            self.statusBar().showMessage("Pipeline finished with errors.")
            # Show resume button if any block is still incomplete
            self._check_resume_available()

        # Persist updated execution counts without prompting the user
        if store.exists(self._pipeline.pipeline_id):
            self.scene.sync_positions()
            store.save(self._pipeline)

        self._run_thread = None
        self._stop_event = None

    def _on_display_updated(
        self, block_id: str, name: str, messages: object, show_full_json: bool
    ) -> None:
        self.display_panel.update_display(name, messages, show_full_json)

    def _on_run_error(self, message: str) -> None:
        self._running = False
        self.task_panel.on_run_finished(False, {})
        self._run_thread = None
        self._stop_event = None
        QMessageBox.critical(self, "Pipeline Error", message)
        self.statusBar().showMessage("Pipeline error — see dialog.")

    def _on_step_paused(self, block_id: str, block_name: str) -> None:
        """Called when the step gate blocks before a block — switch to step-paused UI."""
        self.task_panel.on_step_paused()
        self.statusBar().showMessage(
            f"Paused before '{block_name}' — click Run Step to advance or Play to continue."
        )

    def _on_pipeline_paused(self, block_id: str, block_name: str) -> None:
        """Called when a PauseBlock is reached — show the Resume button."""
        self.task_panel.show_pause_resume_button(True)
        self.statusBar().showMessage(f"Pipeline paused at '{block_name}' — click Resume to continue.")

    def _on_pause_resume_clicked(self) -> None:
        """Resume a pipeline that is waiting at a pause_block."""
        self.task_panel.show_pause_resume_button(False)
        if self._run_thread:
            self._run_thread.resume_pause()
        self.statusBar().showMessage(f"Resuming pipeline '{self._pipeline.name}'…")

    def _on_input_required(self, block_id: str, block_name: str) -> None:
        """Show a prompt dialog when an empty UserInputBlock fires at runtime."""
        from harness_ui.panels.user_input_prompt_dialog import UserInputPromptDialog
        dlg = UserInputPromptDialog(block_name, parent=self)
        dlg.exec()
        text = dlg.text
        if self._run_thread:
            self._run_thread.provide_input(text)

    def _on_permission_required(
        self, block_id: str, tool_name: str, description: str, details: str
    ) -> None:
        """Show an allow/deny dialog when a tool needs user approval at runtime."""
        from harness_ui.panels.permission_dialog import PermissionDialog
        dlg = PermissionDialog(tool_name, description, details, parent=self)
        dlg.exec()
        if self._run_thread:
            self._run_thread.grant_permission(dlg.allowed)

    # ------------------------------------------------------------------
    # Resume helpers
    # ------------------------------------------------------------------

    def _check_resume_available(self) -> None:
        has = TaskManager.has_incomplete_task(self._pipeline.pipeline_id)
        self.task_panel.show_resume_button(has)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, parent=self)
        dlg.exec()

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def _apply_theme(self) -> None:
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #1a1a2e;
                color: #ccccdd;
                font-family: "Segoe UI", sans-serif;
            }
            QDockWidget { color: #ccccdd; }
            QDockWidget::title {
                background: #1e1e2e;
                padding: 4px;
                border-bottom: 1px solid #333;
                font-size: 9pt;
                color: #888899;
            }
            QMessageBox { background: #1e1e2e; color: #ccccdd; }
            QInputDialog { background: #1e1e2e; color: #ccccdd; }
        """)
