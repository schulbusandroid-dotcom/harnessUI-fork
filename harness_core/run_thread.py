"""
core/run_thread.py — QThread wrapper that runs a PipelineRunner off the UI thread.

Why this exists
---------------
PipelineRunner.run() is a blocking call — it calls LM Studio and waits for
replies. Running it on Qt's main thread would freeze the window completely
until the pipeline finishes. This QThread subclass runs the runner in a
background thread and communicates back to the UI exclusively through Qt
signals, which are thread-safe.

Usage (in MainWindow)
---------------------
    self._stop_event = threading.Event()
    runner = PipelineRunner(pipeline, ..., stop_event=self._stop_event)
    self._run_thread = RunThread(runner)
    self._run_thread.status_changed.connect(task_panel.update_block_status)
    self._run_thread.status_changed.connect(scene.set_block_status_slot)
    self._run_thread.run_finished.connect(self._on_run_finished)
    self._run_thread.run_error.connect(self._on_run_error)
    self._run_thread.start()

To stop:
    self._stop_event.set()   # runner finishes current block then halts
"""

from __future__ import annotations
import threading
from PyQt6.QtCore import QThread, pyqtSignal
from harness_core.runner import PipelineRunner, RunnerError


class RunThread(QThread):
    """
    Runs PipelineRunner.run() in a background thread.

    Signals
    -------
    status_changed(block_id, status, error)
        Emitted for every block status change.
        error is an empty string when there is no error.
        Connect to TaskPanel.update_block_status and CanvasScene.set_block_status.

    run_finished(success)
        Emitted once when runner.run() returns normally.
        success is True if all blocks reached "done".

    run_error(message)
        Emitted if RunnerError or any unexpected exception escapes run().
        The UI should show a dialog with the message and reset to idle.
    """

    status_changed      = pyqtSignal(str, str, str)       # block_id, status, error
    run_finished        = pyqtSignal(bool)                # success
    run_error           = pyqtSignal(str)                 # error message
    display_updated     = pyqtSignal(str, str, object, bool)  # block_id, name, messages, show_full_json
    input_required      = pyqtSignal(str, str)            # block_id, block_name
    pause_required      = pyqtSignal(str, str)            # block_id, block_name
    step_paused         = pyqtSignal(str, str)            # block_id, block_name — emitted when gate blocks
    permission_required = pyqtSignal(str, str, str, str)  # block_id, tool_name, description, details

    def __init__(self, runner: PipelineRunner, parent=None):
        super().__init__(parent)
        self._runner = runner
        self._input_event = threading.Event()
        self._input_text: str = ""
        self._pause_event = threading.Event()
        self._step_mode   = False
        self._at_gate     = False
        self._step_event  = threading.Event()
        self._play_event  = threading.Event()
        self._permission_event  = threading.Event()
        self._permission_result: bool = False
        # Wire the runner's callbacks to emit our signals.
        # This is set here rather than in MainWindow so the thread
        # owns the wiring and there is no risk of calling Qt from
        # a lambda that outlives the thread.
        self._runner.on_status              = self._on_status_callback
        self._runner.on_display             = self._on_display_callback
        self._runner.on_input_required      = self._on_input_required_callback
        self._runner.on_pause               = self._on_pause_callback
        self._runner.on_permission_required = self._on_permission_required_callback
        self._runner.step_gate              = self._gate_callback

    # ------------------------------------------------------------------
    # Thread entry point
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Called automatically by QThread.start(). Runs in background thread."""
        try:
            success = self._runner.run()
            self.run_finished.emit(success)
        except RunnerError as exc:
            self.run_error.emit(str(exc))
        except Exception as exc:
            self.run_error.emit(f"Unexpected error: {type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------
    # Status bridge
    # ------------------------------------------------------------------

    def _on_status_callback(
        self,
        block_id: str,
        status: str,
        error: str | None,
    ) -> None:
        """Called by the runner in the background thread on every status change."""
        self.status_changed.emit(block_id, status, error or "")

    def _on_display_callback(
        self,
        block_id: str,
        name: str,
        messages: list,
        show_full_json: bool,
    ) -> None:
        """Called by the runner after a display block executes successfully."""
        self.display_updated.emit(block_id, name, messages, show_full_json)

    def _on_input_required_callback(self, block_id: str, name: str) -> str:
        """Called from the background thread when an empty UserInputBlock is reached.
        Emits input_required and blocks until provide_input() is called from the UI."""
        self._input_event.clear()
        self._input_text = ""
        self.input_required.emit(block_id, name)
        # Poll so a stop request can interrupt the wait without freezing forever.
        while not self._input_event.wait(timeout=0.1):
            if self._runner.stop_event and self._runner.stop_event.is_set():
                return ""
        return self._input_text

    def provide_input(self, text: str) -> None:
        """Called from the main (UI) thread to supply text and unblock the runner."""
        self._input_text = text
        self._input_event.set()

    def _on_pause_callback(self, block_id: str, name: str) -> None:
        """Called from the background thread when a PauseBlock is reached.
        Emits pause_required and blocks until resume_pause() is called from the UI."""
        self._pause_event.clear()
        self.pause_required.emit(block_id, name)
        while not self._pause_event.wait(timeout=0.1):
            if self._runner.stop_event.is_set():
                return

    def resume_pause(self) -> None:
        """Called from the main (UI) thread to unblock a paused runner."""
        self._pause_event.set()

    def _on_permission_required_callback(
        self,
        block_id: str,
        tool_name: str,
        description: str,
        details: str,
    ) -> bool:
        """Called from the background thread when a tool needs user approval.
        Emits permission_required and blocks until grant_permission() is called."""
        self._permission_event.clear()
        self._permission_result = False
        self.permission_required.emit(block_id, tool_name, description, details)
        while not self._permission_event.wait(timeout=0.1):
            if self._runner.stop_event and self._runner.stop_event.is_set():
                return False
        return self._permission_result

    def grant_permission(self, allow: bool) -> None:
        """Called from the main (UI) thread to approve or deny a tool action."""
        self._permission_result = allow
        self._permission_event.set()

    # ------------------------------------------------------------------
    # Step-by-step controls (called from the UI thread)
    # ------------------------------------------------------------------

    def pause(self) -> None:
        """Request step mode — runner will gate before the next block."""
        self._play_event.clear()
        self._step_mode = True

    def step(self) -> None:
        """Allow exactly one block to proceed, then re-gate."""
        self._step_event.set()

    def resume_continuous(self) -> None:
        """Exit step mode and let the pipeline run freely."""
        self._step_mode = False
        self._play_event.set()

    def _gate_callback(self, block_id: str, block_name: str) -> None:
        """Called by the runner before every block. Blocks when in step mode."""
        if not self._step_mode:
            return
        self._at_gate = True
        self.step_paused.emit(block_id, block_name)
        while True:
            if self._step_event.wait(timeout=0.05):
                self._step_event.clear()
                break
            if self._play_event.is_set():
                self._play_event.clear()
                self._step_mode = False
                break
            if self._runner.stop_event.is_set():
                break
        self._at_gate = False
