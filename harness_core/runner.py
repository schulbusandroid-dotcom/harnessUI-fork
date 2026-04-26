"""
core/runner.py — Executes a pipeline by walking its graph.

Execution model
---------------
1.  Validate the pipeline (structural checks).
2.  Build an execution_plan() — an ordered list of items where each item
    is either a single block_id (normal block) or a list[str] (loop SCC).
3.  For each item in the plan:
      a. Single block: run exactly once (same as before).
      b. Loop SCC   : run iteratively until the LoopControllerBlock routes
                      messages to its "exit" output.
4.  On full success, delete the task file. On failure, leave it for resume.

Loop execution (_run_loop)
--------------------------
- The LoopControllerBlock acts as the anchor for each cycle.
- Back-edges are pipes that carry feedback from the loop body back to the
  LoopControllerBlock. They are naturally handled by letting _distribute_outputs
  overwrite the pipe buffer each iteration.
- External input pipes (from outside the SCC) are cleared after the first
  iteration so they do not accumulate across passes.
- The LoopControllerBlock's current_iteration is reset to 0 at the start
  of each pipeline run.

Status values
-------------
  "pending"  — not yet reached
  "running"  — currently executing (or retrying)
  "done"     — completed successfully
  "failed"   — exhausted retries, gave up
  "skipped"  — not attempted (upstream failed or stop requested)
"""

from __future__ import annotations
import time
import threading
from collections import deque
from typing import Callable

from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message
from harness_core.graph import execution_plan, validate_pipeline
from harness_core.task_manager import TaskManager


StatusCallback            = Callable[[str, str, str | None], None]
DisplayCallback           = Callable[[str, str, list, bool], None]
InputRequiredCallback     = Callable[[str, str], str]
PauseCallback             = Callable[[str, str], None]
LoopIterationCallback     = Callable[[str, int, int], None]   # (block_id, iteration, max)
StepGateCallback          = Callable[[str, str], None]        # (block_id, block_name) — blocks until allowed
PermissionRequiredCallback = Callable[[str, str, str, str], bool]  # (block_id, tool_name, description, details) -> allow


class RunnerError(Exception):
    """Raised when the runner cannot start due to a pipeline configuration problem."""


class PipelineRunner:
    """
    Executes a Pipeline block-by-block (or loop-by-loop) in dependency order.

    Parameters
    ----------
    pipeline          : the Pipeline to run
    max_retries       : how many times to retry a failing block (default 3)
    retry_delay       : seconds between retry attempts (default 1.0)
    stop_on_failure   : abort and skip remaining blocks on first failure
    on_status         : callback(block_id, status, error) fired on every change
    on_display        : callback(block_id, name, messages, show_full_json)
    on_input_required : callback(block_id, name) -> str
    on_pause          : callback(block_id, name) — blocks until user resumes
    on_loop_iteration : callback(block_id, iteration, max_iterations) fired
                        after each loop iteration completes
    task_manager      : optional TaskManager; auto-created if not provided
    stop_event        : threading.Event; set this to request a clean stop
    resume            : if True, blocks already "done" in task_manager are skipped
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
        on_loop_iteration: LoopIterationCallback | None = None,
        on_permission_required: PermissionRequiredCallback | None = None,
        task_manager: TaskManager | None = None,
        stop_event: threading.Event | None = None,
        resume: bool = False,
    ):
        self.pipeline               = pipeline
        self.max_retries            = max_retries
        self.retry_delay            = retry_delay
        self.stop_on_failure        = stop_on_failure
        self.on_status              = on_status
        self.on_display             = on_display
        self.on_input_required      = on_input_required
        self.on_pause               = on_pause
        self.on_loop_iteration      = on_loop_iteration
        self.on_permission_required = on_permission_required
        self.stop_event             = stop_event if stop_event is not None else threading.Event()
        self.resume                 = resume
        self.step_gate: StepGateCallback | None = None

        self.task_manager = task_manager or TaskManager(
            pipeline_id=pipeline.pipeline_id,
            pipeline_name=pipeline.name,
        )

        self.status: dict[str, str] = {
            bid: "pending" for bid in pipeline.blocks
        }
        self.errors: dict[str, str] = {}
        self._order: list[str] = []   # flat list of all block_ids, for task manager

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> bool:
        """Execute the pipeline. Returns True if all blocks reached 'done'."""
        errors = validate_pipeline(self.pipeline)
        if errors:
            raise RunnerError(
                "Pipeline has structural errors:\n" +
                "\n".join(f"  - {e}" for e in errors)
            )

        plan = execution_plan(self.pipeline)

        # Flat list of all block IDs in plan order (for task manager)
        self._order = []
        for item in plan:
            if isinstance(item, str):
                self._order.append(item)
            else:
                self._order.extend(item)

        if self.resume:
            for bid in self._order:
                saved = self.task_manager.get_status(bid)
                if saved:
                    self.status[bid] = saved
        else:
            self.task_manager.init_blocks(self._order)

        # Clear all pipe buffers before running
        for pipe in self.pipeline.pipes.values():
            pipe.clear()

        failed_blocks: set[str] = set()

        for plan_idx, item in enumerate(plan):
            # Stop requested externally — skip everything remaining
            if self.stop_event.is_set():
                item_ids = [item] if isinstance(item, str) else item
                for bid in item_ids:
                    self._set_status(bid, "skipped")
                    failed_blocks.add(bid)
                continue

            if isinstance(item, str):
                # ── Normal single block ──────────────────────────────────
                block_id = item
                block    = self.pipeline.blocks[block_id]

                if self.resume and self.status.get(block_id) == "done":
                    print(f"[Runner] Resuming — skipping already-done block: {block.name}")
                    continue

                upstream_failed = any(
                    p.source_block_id in failed_blocks
                    for p in self.pipeline.pipes_into(block_id)
                )
                if upstream_failed:
                    self._set_status(block_id, "skipped")
                    failed_blocks.add(block_id)
                    continue

                count_before = block.execution_count
                success = self._run_block_with_retries(block)

                if success:
                    self._distribute_outputs(block)
                    if block.execution_count > count_before:
                        self._maybe_fire_display(block)
                else:
                    failed_blocks.add(block_id)
                    if self.stop_on_failure:
                        self._skip_remaining(plan, plan_idx, failed_blocks)
                        break

            else:
                # ── Loop SCC ─────────────────────────────────────────────
                scc     = item
                scc_set = set(scc)

                upstream_failed = any(
                    p.source_block_id in failed_blocks
                    for p in self.pipeline.pipes.values()
                    if p.target_block_id in scc_set and p.source_block_id not in scc_set
                )
                if upstream_failed:
                    for bid in scc:
                        self._set_status(bid, "skipped")
                        failed_blocks.add(bid)
                    continue

                success = self._run_loop(scc, failed_blocks)

                if not success and self.stop_on_failure:
                    self._skip_remaining(plan, plan_idx, failed_blocks)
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
    # Loop execution
    # ------------------------------------------------------------------

    def _run_loop(self, scc: list[str], failed_blocks: set[str]) -> bool:
        """
        Execute a loop SCC iteratively until the LoopControllerBlock exits.

        Returns True on success, False if any block failed or stop was requested.
        """
        from harness_core.blocks.loop_controller_block import LoopControllerBlock

        scc_set = set(scc)

        # Locate the LoopControllerBlock (guaranteed by validate_pipeline)
        loop_ctrl_id = next(
            bid for bid in scc
            if isinstance(self.pipeline.blocks[bid], LoopControllerBlock)
        )
        loop_ctrl: LoopControllerBlock = self.pipeline.blocks[loop_ctrl_id]  # type: ignore[assignment]
        loop_ctrl.current_iteration = 0

        # Pipes from outside the SCC into SCC blocks (cleared after first pass)
        external_scc_pipes = [
            p for p in self.pipeline.pipes.values()
            if p.source_block_id not in scc_set and p.target_block_id in scc_set
        ]

        # Internal execution order: topological sort ignoring back-edges
        internal_order = self._scc_internal_order(scc, scc_set, loop_ctrl_id)

        # Reset all SCC blocks to "pending" (loops always re-run from scratch)
        for bid in scc:
            self._set_status(bid, "pending")

        first_iteration = True

        while True:
            if self.stop_event.is_set():
                for bid in scc:
                    self._set_status(bid, "skipped")
                    failed_blocks.add(bid)
                return False

            # After the first pass, clear external input pipes so stale upstream
            # messages don't accumulate alongside the loop feedback.
            if not first_iteration:
                for p in external_scc_pipes:
                    p.clear()
            first_iteration = False

            loop_exiting = False

            for block_id in internal_order:
                block = self.pipeline.blocks[block_id]

                if self.stop_event.is_set():
                    self._set_status(block_id, "skipped")
                    failed_blocks.add(block_id)
                    return False

                count_before = block.execution_count
                success = self._run_block_with_retries(block)
                if not success:
                    failed_blocks.add(block_id)
                    return False

                self._distribute_outputs(block)
                if block.execution_count > count_before:
                    self._maybe_fire_display(block)

                # After LoopControllerBlock runs, check whether it chose to exit.
                # Inspect _last_output directly — works even when no pipe is
                # connected to the exit node (e.g. the loop is the last block).
                if block_id == loop_ctrl_id:
                    exit_node_id = loop_ctrl.output_nodes[1].node_id
                    last_out = getattr(loop_ctrl, "_last_output", {})
                    if exit_node_id in last_out:
                        loop_exiting = True
                        break   # skip running body blocks this iteration

            # Fire the iteration callback (even on the exit iteration)
            if self.on_loop_iteration:
                self.on_loop_iteration(
                    loop_ctrl_id,
                    loop_ctrl.current_iteration,
                    loop_ctrl.max_iterations,
                )

            if loop_exiting:
                # Mark any SCC blocks that didn't run on the exit pass as skipped
                for bid in scc:
                    if self.status.get(bid) not in ("done", "failed"):
                        self._set_status(bid, "skipped")
                break

        return True

    def _scc_internal_order(
        self, scc: list[str], scc_set: set[str], loop_ctrl_id: str
    ) -> list[str]:
        """
        Topological sort of blocks within an SCC, treating all pipes that
        target the LoopControllerBlock as back-edges (excluded from ordering).

        This ensures the LoopControllerBlock runs first each iteration and
        body blocks follow in dependency order.
        """
        in_degree:  dict[str, int]       = {bid: 0  for bid in scc}
        downstream: dict[str, list[str]] = {bid: [] for bid in scc}

        for pipe in self.pipeline.pipes.values():
            src = pipe.source_block_id
            tgt = pipe.target_block_id
            if src not in scc_set or tgt not in scc_set:
                continue
            if tgt == loop_ctrl_id:
                continue   # back-edge — skip so LC has in_degree 0
            in_degree[tgt] += 1
            downstream[src].append(tgt)

        queue: deque[str] = deque(bid for bid, deg in in_degree.items() if deg == 0)
        order: list[str]  = []

        while queue:
            bid = queue.popleft()
            order.append(bid)
            for child in downstream[bid]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)

        # Append any blocks not reached (shouldn't happen with a valid SCC)
        order.extend(bid for bid in scc if bid not in order)
        return order

    # ------------------------------------------------------------------
    # Single-block helpers
    # ------------------------------------------------------------------

    def _run_block_with_retries(self, block: BaseBlock) -> bool:
        if self.step_gate:
            self.step_gate(block.block_id, block.name)
            if self.stop_event.is_set():
                self._set_status(block.block_id, "skipped")
                return False

        from harness_core.blocks.agent_block import AgentBlock
        if isinstance(block, AgentBlock) and block.enabled_tools:
            block._on_permission_required = self.on_permission_required

        from harness_core.blocks.decider_block import DeciderBlock
        if isinstance(block, DeciderBlock) and block.enabled_tools:
            block._on_permission_required = self.on_permission_required

        from harness_core.blocks.user_input_block import UserInputBlock
        _clear_user_text_after_run = False
        if isinstance(block, UserInputBlock) and self.on_input_required:
            needs_prompt = not block.remember_message or not block.user_text.strip()
            if needs_prompt:
                block.user_text = self.on_input_required(block.block_id, block.name)
            if not block.remember_message:
                _clear_user_text_after_run = True

        if block.BLOCK_TYPE == "pause" and self.on_pause:
            self._set_status(block.block_id, "running")
            self.on_pause(block.block_id, block.name)
            if self.stop_event.is_set():
                self._set_status(block.block_id, "skipped")
                return False

        if block.BLOCK_TYPE == "stop":
            self._set_status(block.block_id, "done")
            self.stop_event.set()
            return True

        # Dead-branch skip: if every incoming pipe is empty the block sits on
        # the unchosen side of a DeciderBlock (or a cascaded empty path).
        # Produce empty outputs and mark done without calling block.run().
        # UserInputBlock is exempt: it always injects user text regardless of
        # whether its optional "messages in" trigger pipe carries messages
        # (e.g. when a StartBlock — which emits [] by design — is upstream).
        incoming = self.pipeline.pipes_into(block.block_id)
        if (incoming
                and all(not p.messages for p in incoming)
                and block.BLOCK_TYPE != "user_input"):
            block._last_output = {n.node_id: [] for n in block.output_nodes}
            self._set_status(block.block_id, "done")
            return True

        self._set_status(block.block_id, "running")
        inputs = self._gather_inputs(block)

        attempt = 0
        while True:
            if self.stop_event.is_set():
                self._set_status(block.block_id, "skipped")
                return False

            try:
                output = block.run(inputs)
                if _clear_user_text_after_run:
                    block.user_text = ""
                block._last_output = output
                block.execution_count += 1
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

    def _maybe_fire_display(self, block: BaseBlock) -> None:
        if block.BLOCK_TYPE == "display" and self.on_display:
            self.on_display(
                block.block_id,
                block.name,
                getattr(block, "last_received", []),
                getattr(block, "show_full_json", False),
            )

    def _get_block_output(self, block_id: str) -> list[Message]:
        block = self.pipeline.blocks.get(block_id)
        if block is None:
            return []
        output = getattr(block, "_last_output", {})
        msgs: list[Message] = []
        for node_msgs in output.values():
            msgs.extend(node_msgs)
        return msgs

    def _skip_remaining(
        self,
        plan: list[str | list[str]],
        current_idx: int,
        failed_blocks: set[str],
    ) -> None:
        """Mark all plan items after current_idx as skipped."""
        for future_item in plan[current_idx + 1:]:
            future_ids = [future_item] if isinstance(future_item, str) else future_item
            for bid in future_ids:
                self._set_status(bid, "skipped")
                failed_blocks.add(bid)

    def _set_status(self, block_id: str, status: str, error: str | None = None) -> None:
        self.status[block_id] = status
        self.task_manager.set_status(block_id, status, error=error)
        if self.on_status:
            self.on_status(block_id, status, error)
