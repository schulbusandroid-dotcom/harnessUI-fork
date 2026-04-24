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

    status_changed  = pyqtSignal(str, str, str)       # block_id, status, error
    run_finished    = pyqtSignal(bool)                # success
    run_error       = pyqtSignal(str)                 # error message
    display_updated = pyqtSignal(str, str, object, bool)  # block_id, name, messages, show_full_json

    def __init__(self, runner: PipelineRunner, parent=None):
        super().__init__(parent)
        self._runner = runner
        # Wire the runner's on_status callback to emit our signal.
        # This is set here rather than in MainWindow so the thread
        # owns the wiring and there is no risk of calling Qt from
        # a lambda that outlives the thread.
        self._runner.on_status  = self._on_status_callback
        self._runner.on_display = self._on_display_callback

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
