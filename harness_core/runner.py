"""
core/runner.py — Executes a pipeline by walking its graph.

Execution model
---------------
1.  Validate the pipeline (no cycles, at least one block).
2.  Topologically sort the blocks — this gives a guaranteed safe order.
3.  For each block in order:
      a. If resuming and block is already "done", skip it.
      b. If stop_event is set, mark remaining blocks skipped and abort.
      c. Gather all Message lists from incoming pipes -> build inputs dict.
      d. Call block.run(inputs) with retry logic.
      e. Distribute output Message lists onto outgoing pipes.
      f. Update status in the TaskManager and save to disk.
4.  On full success, delete the task file. On failure, leave it for resume.

Status values
-------------
  "pending"  — not yet reached
  "running"  — currently executing (or retrying)
  "done"     — completed successfully
  "failed"   — exhausted retries, gave up
  "skipped"  — not attempted (upstream failed or stop requested)

Parameters
----------
  stop_event  : threading.Event checked between blocks for clean stop
  resume      : if True, skip blocks already marked "done" in task_manager
"""

from __future__ import annotations
import time
import threading
from typing import Callable

from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message
from harness_core.graph import topological_sort, validate_pipeline
from harness_core.task_manager import TaskManager


StatusCallback        = Callable[[str, str, str | None], None]
DisplayCallback       = Callable[[str, str, list, bool], None]
InputRequiredCallback = Callable[[str, str], str]
PauseCallback         = Callable[[str, str], None]


class RunnerError(Exception):
    """Raised when the runner cannot start due to a pipeline configuration problem."""


class PipelineRunner:
    """
    Executes a Pipeline block-by-block in topological order.

    Parameters
    ----------
    pipeline        : the Pipeline to run
    max_retries     : how many times to retry a failing block (default 3)
    retry_delay     : seconds between retry attempts (default 1.0)
    stop_on_failure : abort and skip remaining blocks on first failure
    on_status       : callback(block_id, status, error) fired on every change
    on_display      : callback(block_id, name, messages, show_full_json) fired
                      after each display block executes successfully
    on_input_required : callback(block_id, name) -> str, called when a
                      UserInputBlock with empty user_text is about to run;
                      should block until the user supplies text (or empty)
    on_pause        : callback(block_id, name), called when a PauseBlock is
                      reached; should block until the user clicks Resume
    task_manager    : optional TaskManager; auto-created if not provided
    stop_event      : threading.Event; set this to request a clean stop
    resume          : if True, blocks already "done" in task_manager are skipped
    """

    def __init__(
        self,
        pipeline: Pipeline,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        stop_on_failure: bool = True,
        on_status: StatusCallback | None = None,
        on_display: DisplayCallback | None = None,
        on_input_required: InputRequiredCallback | None = None,
        on_pause: PauseCallback | None = None,
        task_manager: TaskManager | None = None,
        stop_event: threading.Event | None = None,
        resume: bool = False,
    ):
        self.pipeline        = pipeline
        self.max_retries     = max_retries
        self.retry_delay     = retry_delay
        self.stop_on_failure = stop_on_failure
        self.on_status          = on_status
        self.on_display         = on_display
        self.on_input_required  = on_input_required
        self.on_pause           = on_pause
        # Always ensure stop_event is a real Event so stop_block can set it
        self.stop_event         = stop_event if stop_event is not None else threading.Event()
        self.resume          = resume

        self.task_manager = task_manager or TaskManager(
            pipeline_id=pipeline.pipeline_id,
            pipeline_name=pipeline.name,
        )

        self.status: dict[str, str] = {
            bid: "pending" for bid in pipeline.blocks
        }
        self.errors: dict[str, str] = {}
        self._order: list[str] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> bool:
        """
        Execute the pipeline. Returns True if all blocks reached "done".
        Raises RunnerError if the pipeline is structurally invalid.
        """
        errors = validate_pipeline(self.pipeline)
        if errors:
            raise RunnerError(
                "Pipeline has structural errors:\n" +
                "\n".join(f"  - {e}" for e in errors)
            )

        self._order = topological_sort(self.pipeline)

        # Resume: preserve existing task state; otherwise init fresh
        if self.resume:
            # Sync in-memory status from what was saved on disk
            for bid in self._order:
                saved = self.task_manager.get_status(bid)
                if saved:
                    self.status[bid] = saved
        else:
            self.task_manager.init_blocks(self._order)

        # Clear all pipe buffers (even on resume — pipe data is not persisted)
        for pipe in self.pipeline.pipes.values():
            pipe.clear()

        failed_blocks: set[str] = set()

        for block_id in self._order:
            block = self.pipeline.blocks[block_id]

            # Resume: skip already-completed blocks
            if self.resume and self.status.get(block_id) == "done":
                print(f"[Runner] Resuming — skipping already-done block: {block.name}")
                continue

            # Stop requested externally
            if self.stop_event and self.stop_event.is_set():
                self._set_status(block_id, "skipped")
                failed_blocks.add(block_id)
                continue

            # Upstream block failed
            upstream_failed = any(
                p.source_block_id in failed_blocks
                for p in self.pipeline.pipes_into(block_id)
            )
            if upstream_failed:
                self._set_status(block_id, "skipped")
                failed_blocks.add(block_id)
                continue

            success = self._run_block_with_retries(block)

            if success:
                self._distribute_outputs(block)
                if block.BLOCK_TYPE == "display" and self.on_display:
                    self.on_display(
                        block.block_id,
                        block.name,
                        getattr(block, "last_received", []),
                        getattr(block, "show_full_json", False),
                    )
            else:
                failed_blocks.add(block_id)
                if self.stop_on_failure:
                    remaining = self._order[self._order.index(block_id) + 1:]
                    for rid in remaining:
                        self._set_status(rid, "skipped")
                        failed_blocks.add(rid)
                    break

        all_done = all(s == "done" for s in self.status.values())

        if all_done:
            TaskManager.clear(
                self.pipeline.pipeline_id,
                tasks_dir=self.task_manager.tasks_dir,
            )

        return all_done

    def get_status(self, block_id: str) -> str:
        return self.status.get(block_id, "unknown")

    def get_error(self, block_id: str) -> str | None:
        return self.errors.get(block_id)

    def results(self) -> dict[str, list[Message]]:
        """Return final output messages from all terminal blocks."""
        from harness_core.graph import find_end_blocks
        end_ids = find_end_blocks(self.pipeline)
        return {bid: self._get_block_output(bid) for bid in end_ids}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _run_block_with_retries(self, block: BaseBlock) -> bool:
        from harness_core.blocks.user_input_block import UserInputBlock
        if (
            isinstance(block, UserInputBlock)
            and not block.user_text.strip()
            and self.on_input_required
        ):
            block.user_text = self.on_input_required(block.block_id, block.name)

        # Pause block: suspend execution until the user resumes
        if block.BLOCK_TYPE == "pause" and self.on_pause:
            self._set_status(block.block_id, "running")
            self.on_pause(block.block_id, block.name)
            # on_pause is a blocking call; if stop was requested while paused,
            # the stop_event will already be set — the outer loop will handle it
            if self.stop_event.is_set():
                self._set_status(block.block_id, "skipped")
                return False

        # Stop block: mark done then signal all subsequent blocks to be skipped
        if block.BLOCK_TYPE == "stop":
            self._set_status(block.block_id, "done")
            self.stop_event.set()
            return True

        self._set_status(block.block_id, "running")
        inputs = self._gather_inputs(block)

        attempt = 0
        while True:
            # Check for stop between retry attempts too
            if self.stop_event and self.stop_event.is_set():
                self._set_status(block.block_id, "skipped")
                return False

            try:
                output = block.run(inputs)
                block._last_output = output
                self._set_status(block.block_id, "done")
                return True

            except Exception as exc:
                attempt += 1
                self.task_manager.increment_retry(block.block_id)
                error_msg = f"{type(exc).__name__}: {exc}"

                if attempt <= self.max_retries:
                    print(
                        f"[Runner] Block '{block.name}' failed "
                        f"(attempt {attempt}/{self.max_retries}): {error_msg}"
                    )
                    time.sleep(self.retry_delay)
                else:
                    self.errors[block.block_id] = error_msg
                    self._set_status(block.block_id, "failed", error=error_msg)
                    print(f"[Runner] Block '{block.name}' FAILED after {attempt} attempts.")
                    return False

    def _gather_inputs(self, block: BaseBlock) -> dict[str, list[Message]]:
        inputs: dict[str, list[Message]] = {}
        for pipe in self.pipeline.pipes_into(block.block_id):
            node_id = pipe.target_node_id
            inputs.setdefault(node_id, [])
            inputs[node_id].extend(pipe.messages)
        return inputs

    def _distribute_outputs(self, block: BaseBlock) -> None:
        output: dict[str, list[Message]] = getattr(block, "_last_output", {})
        for pipe in self.pipeline.pipes_from(block.block_id):
            pipe.messages = output.get(pipe.source_node_id, [])

    def _get_block_output(self, block_id: str) -> list[Message]:
        block = self.pipeline.blocks.get(block_id)
        if block is None:
            return []
        output = getattr(block, "_last_output", {})
        msgs: list[Message] = []
        for node_msgs in output.values():
            msgs.extend(node_msgs)
        return msgs

    def _set_status(self, block_id: str, status: str, error: str | None = None) -> None:
        self.status[block_id] = status
        self.task_manager.set_status(block_id, status, error=error)
        if self.on_status:
            self.on_status(block_id, status, error)
