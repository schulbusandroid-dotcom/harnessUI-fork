"""
tests/test_runner.py — Unit tests for PipelineRunner.

These tests use simple fake blocks that don't call any LLM API.
A FakeBlock runs instantly and either succeeds or raises on demand.
"""

import pytest
import time
from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
from harness_core.message import Message, make_message, make_node
from harness_core.runner import PipelineRunner, RunnerError
from harness_core.task_manager import TaskManager


# ---------------------------------------------------------------------------
# Fake blocks for testing
# ---------------------------------------------------------------------------

class PassThroughBlock(BaseBlock):
    """A block that passes its input straight through to output."""
    BLOCK_TYPE = "passthrough"

    def __init__(self, name="Pass", fail_times=0, block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [make_node("in", "input")]
        self.output_nodes = [make_node("out", "output")]
        self.fail_times = fail_times   # raise an error this many times before succeeding
        self._call_count = 0

    def run(self, inputs):
        self._call_count += 1
        if self._call_count <= self.fail_times:
            raise RuntimeError(f"Simulated failure #{self._call_count}")
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        out_msg = make_message("assistant", f"[{self.name}] processed", self.block_id)
        return {self.output_nodes[0].node_id: msgs + [out_msg]}

    def _extra_to_dict(self): return {}
    def _extra_from_dict(self, data): pass


class AlwaysFailBlock(BaseBlock):
    """A block that always raises an exception."""
    BLOCK_TYPE = "always_fail"

    def __init__(self, name="Fail", block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [make_node("in", "input")]
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs):
        raise ValueError("This block always fails.")

    def _extra_to_dict(self): return {}
    def _extra_from_dict(self, data): pass


def _make_runner(pipeline, max_retries=0, retry_delay=0.0,
                 stop_on_failure=True, tasks_dir=None, tmp_path=None):
    """Helper to build a runner with a TaskManager that writes to tmp_path."""
    td = str(tmp_path) if tmp_path else "/tmp/agent_harness_tests"
    tm = TaskManager(pipeline.pipeline_id, pipeline.name, tasks_dir=td)
    return PipelineRunner(
        pipeline=pipeline,
        max_retries=max_retries,
        retry_delay=retry_delay,
        stop_on_failure=stop_on_failure,
        task_manager=tm,
    )


def _connect(p, src, tgt):
    """Helper: connect src.output_nodes[0] → tgt.input_nodes[0]."""
    p.add_pipe(ConnectorPipe(
        source_block_id=src.block_id,
        source_node_id=src.output_nodes[0].node_id,
        target_block_id=tgt.block_id,
        target_node_id=tgt.input_nodes[0].node_id,
    ))


# ---------------------------------------------------------------------------
# Basic execution
# ---------------------------------------------------------------------------

class TestRunnerBasic:
    def test_single_block_runs(self, tmp_path):
        p = Pipeline()
        b = UserInputBlock()
        b.user_text = "Hello"
        p.add_block(b)
        runner = _make_runner(p, tmp_path=tmp_path)
        result = runner.run()
        assert result is True
        assert runner.get_status(b.block_id) == "done"

    def test_linear_chain_all_done(self, tmp_path):
        p = Pipeline()
        inp = UserInputBlock()
        inp.user_text = "Start"
        mid = PassThroughBlock(name="Mid")
        end = PassThroughBlock(name="End")
        p.add_block(inp)
        p.add_block(mid)
        p.add_block(end)
        _connect(p, inp, mid)
        _connect(p, mid, end)
        runner = _make_runner(p, tmp_path=tmp_path)
        result = runner.run()
        assert result is True
        for bid in p.blocks:
            assert runner.get_status(bid) == "done"

    def test_messages_flow_through_chain(self, tmp_path):
        p = Pipeline()
        inp = UserInputBlock()
        inp.user_text = "Hello"
        pt = PassThroughBlock(name="PT")
        p.add_block(inp)
        p.add_block(pt)
        _connect(p, inp, pt)
        runner = _make_runner(p, tmp_path=tmp_path)
        runner.run()
        # The passthrough block should have received the user message
        output = runner._get_block_output(pt.block_id)
        contents = [m.content for m in output]
        assert "Hello" in contents
        assert any("[PT] processed" in c for c in contents)

    def test_empty_pipeline_raises(self, tmp_path):
        p = Pipeline()
        runner = _make_runner(p, tmp_path=tmp_path)
        with pytest.raises(RunnerError, match="structural"):
            runner.run()

    def test_status_callback_fires(self, tmp_path):
        p = Pipeline()
        b = UserInputBlock()
        b.user_text = "x"
        p.add_block(b)
        events = []
        def on_status(block_id, status, error):
            events.append((block_id, status))
        tm = TaskManager(p.pipeline_id, tasks_dir=str(tmp_path))
        runner = PipelineRunner(p, max_retries=0, retry_delay=0,
                                on_status=on_status, task_manager=tm)
        runner.run()
        statuses = [s for _, s in events]
        assert "running" in statuses
        assert "done" in statuses


# ---------------------------------------------------------------------------
# Retry logic
# ---------------------------------------------------------------------------

class TestRunnerRetries:
    def test_block_succeeds_after_retries(self, tmp_path):
        p = Pipeline()
        b = PassThroughBlock(name="Flaky", fail_times=2)
        p.add_block(b)
        runner = _make_runner(p, max_retries=3, retry_delay=0.0, tmp_path=tmp_path)
        result = runner.run()
        assert result is True
        assert runner.get_status(b.block_id) == "done"
        assert b._call_count == 3   # failed twice, succeeded on third

    def test_block_fails_after_exhausting_retries(self, tmp_path):
        p = Pipeline()
        b = AlwaysFailBlock(name="Doomed")
        p.add_block(b)
        runner = _make_runner(p, max_retries=2, retry_delay=0.0, tmp_path=tmp_path)
        result = runner.run()
        assert result is False
        assert runner.get_status(b.block_id) == "failed"
        assert runner.get_error(b.block_id) is not None

    def test_zero_retries_fails_immediately(self, tmp_path):
        p = Pipeline()
        b = AlwaysFailBlock()
        p.add_block(b)
        runner = _make_runner(p, max_retries=0, retry_delay=0.0, tmp_path=tmp_path)
        result = runner.run()
        assert result is False
        assert runner.get_status(b.block_id) == "failed"

    def test_retry_count_tracked_in_task_manager(self, tmp_path):
        p = Pipeline()
        b = PassThroughBlock(name="Flaky", fail_times=2)
        p.add_block(b)
        runner = _make_runner(p, max_retries=3, retry_delay=0.0, tmp_path=tmp_path)
        runner.run()
        assert runner.task_manager.get_retry_count(b.block_id) == 2


# ---------------------------------------------------------------------------
# Failure propagation
# ---------------------------------------------------------------------------

class TestFailurePropagation:
    def test_downstream_skipped_on_stop(self, tmp_path):
        p = Pipeline()
        fail_b = AlwaysFailBlock(name="Fail")
        after = PassThroughBlock(name="After")
        p.add_block(fail_b)
        p.add_block(after)
        _connect(p, fail_b, after)
        runner = _make_runner(p, max_retries=0, retry_delay=0.0,
                              stop_on_failure=True, tmp_path=tmp_path)
        result = runner.run()
        assert result is False
        assert runner.get_status(fail_b.block_id) == "failed"
        assert runner.get_status(after.block_id) == "skipped"

    def test_continue_on_failure_mode(self, tmp_path):
        """With stop_on_failure=False, independent branches still run."""
        p = Pipeline()
        fail_b = AlwaysFailBlock(name="Fail")
        independent = PassThroughBlock(name="Independent")
        p.add_block(fail_b)
        p.add_block(independent)
        # No pipe between them — they're independent
        runner = _make_runner(p, max_retries=0, retry_delay=0.0,
                              stop_on_failure=False, tmp_path=tmp_path)
        runner.run()
        assert runner.get_status(fail_b.block_id) == "failed"
        assert runner.get_status(independent.block_id) == "done"


# ---------------------------------------------------------------------------
# Splitter and Combine
# ---------------------------------------------------------------------------

class TestSplitterAndCombine:
    def test_splitter_feeds_both_branches(self, tmp_path):
        p = Pipeline()
        inp = UserInputBlock(name="In")
        inp.user_text = "split me"
        spl = SplitterBlock(name="Spl", num_outputs=2)
        a = PassThroughBlock(name="BranchA")
        b = PassThroughBlock(name="BranchB")
        cmb = CombineBlock(name="Cmb", num_inputs=2)

        for block in [inp, spl, a, b, cmb]:
            p.add_block(block)

        p.add_pipe(ConnectorPipe(inp.block_id, inp.output_nodes[0].node_id,
                                 spl.block_id, spl.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(spl.block_id, spl.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(spl.block_id, spl.output_nodes[1].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 cmb.block_id, cmb.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 cmb.block_id, cmb.input_nodes[1].node_id))

        runner = _make_runner(p, tmp_path=tmp_path)
        result = runner.run()
        assert result is True

        # Combined output should contain messages from both branches
        combined_out = runner._get_block_output(cmb.block_id)
        contents = [m.content for m in combined_out]
        assert any("[BranchA]" in c for c in contents)
        assert any("[BranchB]" in c for c in contents)


# ---------------------------------------------------------------------------
# results() helper
# ---------------------------------------------------------------------------

class TestRunnerResults:
    def test_results_from_end_block(self, tmp_path):
        p = Pipeline()
        inp = UserInputBlock()
        inp.user_text = "Result test"
        p.add_block(inp)
        runner = _make_runner(p, tmp_path=tmp_path)
        runner.run()
        results = runner.results()
        assert inp.block_id in results
        assert any("Result test" in m.content for m in results[inp.block_id])


# ---------------------------------------------------------------------------
# Loop execution
# ---------------------------------------------------------------------------

from harness_core.blocks.loop_controller_block import LoopControllerBlock
from harness_core.runner import LoopIterationCallback


def _build_loop_pipeline(max_iterations=3):
    """
    UserInput → LoopController → PassThrough → LoopController (back-edge)
                              ↘ exit (no downstream for simplicity)

    Returns (pipeline, entry, loop_ctrl, body).
    """
    p      = Pipeline(name="Loop")
    entry  = UserInputBlock(name="Entry")
    entry.user_text = "seed"
    lc     = LoopControllerBlock(name="LC", max_iterations=max_iterations)
    body   = PassThroughBlock(name="Body")

    for b in [entry, lc, body]:
        p.add_block(b)

    p.add_pipe(ConnectorPipe(
        entry.block_id, entry.output_nodes[0].node_id,
        lc.block_id,    lc.input_nodes[0].node_id,
    ))
    # LoopController loop-body → Body
    p.add_pipe(ConnectorPipe(
        lc.block_id,   lc.output_nodes[0].node_id,
        body.block_id, body.input_nodes[0].node_id,
    ))
    # Body → LoopController (back-edge)
    p.add_pipe(ConnectorPipe(
        body.block_id, body.output_nodes[0].node_id,
        lc.block_id,   lc.input_nodes[0].node_id,
    ))

    return p, entry, lc, body


class TestLoopExecution:
    def test_loop_runs_n_iterations(self, tmp_path):
        n = 4
        p, entry, lc, body = _build_loop_pipeline(max_iterations=n)
        runner = _make_runner(p, tmp_path=tmp_path)
        result = runner.run()
        # LoopController runs n+1 times (n body passes + 1 exit call)
        assert lc.current_iteration == n + 1
        # Body ran n times
        assert body._call_count == n

    def test_loop_all_blocks_done_after_run(self, tmp_path):
        p, entry, lc, body = _build_loop_pipeline(max_iterations=2)
        runner = _make_runner(p, tmp_path=tmp_path)
        runner.run()
        assert runner.get_status(entry.block_id) == "done"
        assert runner.get_status(lc.block_id)    == "done"
        assert runner.get_status(body.block_id)  == "done"

    def test_loop_iteration_callback_fires(self, tmp_path):
        iterations: list[tuple[int, int]] = []
        def on_iter(block_id, iteration, max_iter):
            iterations.append((iteration, max_iter))

        n = 3
        p, entry, lc, body = _build_loop_pipeline(max_iterations=n)
        tm = TaskManager(p.pipeline_id, tasks_dir=str(tmp_path))
        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            on_loop_iteration=on_iter, task_manager=tm,
        )
        runner.run()
        # Callback fires once per iteration (including the exit iteration)
        assert len(iterations) == n + 1
        assert iterations[0] == (1, n)
        assert iterations[-1] == (n + 1, n)

    def test_loop_inside_linear_pipeline(self, tmp_path):
        """prefix → [loop] → suffix all run correctly."""
        p, entry, lc, body = _build_loop_pipeline(max_iterations=2)
        suffix = PassThroughBlock(name="Suffix")
        p.add_block(suffix)
        # Wire loop exit to suffix (through LoopController exit node)
        p.add_pipe(ConnectorPipe(
            lc.block_id,     lc.output_nodes[1].node_id,
            suffix.block_id, suffix.input_nodes[0].node_id,
        ))
        runner = _make_runner(p, tmp_path=tmp_path)
        result = runner.run()
        assert result is True
        assert runner.get_status(suffix.block_id) == "done"

    def test_loop_messages_flow_through_body(self, tmp_path):
        """Messages sent into the loop should pass through the body block."""
        p, entry, lc, body = _build_loop_pipeline(max_iterations=1)
        runner = _make_runner(p, tmp_path=tmp_path)
        runner.run()
        body_output = runner._get_block_output(body.block_id)
        # Body's PassThroughBlock appends its own message; check it ran
        assert any("[Body] processed" in m.content for m in body_output)

    def test_invalid_pipeline_cycle_raises(self, tmp_path):
        """A cycle without a LoopControllerBlock should raise RunnerError."""
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        a.user_text = "x"; b.user_text = "y"
        p.add_block(a); p.add_block(b)
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        runner = _make_runner(p, tmp_path=tmp_path)
        with pytest.raises(RunnerError, match="structural"):
            runner.run()
