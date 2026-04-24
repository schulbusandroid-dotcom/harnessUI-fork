"""
tests/test_phase5_core.py — Tests for Phase 5 core additions.

Run with:  pytest               (from the agent_harness/ root)
           pytest tests/test_phase5_core.py -v   (verbose)

Covers: auto_layout, stop_event, resume, CommandStack and all command types.
"""

import threading
import time
import pytest

from harness_core.message import make_message, make_node
from harness_core.blocks.base_block import BaseBlock
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
from harness_core.pipeline import Pipeline
from harness_core.runner import PipelineRunner
from harness_core.task_manager import TaskManager
from harness_core.graph import auto_layout
from harness_core.commands import (
    CommandStack,
    AddBlockCommand,
    RemoveBlockCommand,
    AddPipeCommand,
    RemovePipeCommand,
    DuplicateBlockCommand,
)
import harness_core.block_registry as registry


# ---------------------------------------------------------------------------
# Minimal fake blocks — no LLM, no I/O
# ---------------------------------------------------------------------------

class EchoBlock(BaseBlock):
    """Passes input through and appends one assistant message."""
    BLOCK_TYPE = "echo_p5"

    def __init__(self, name="Echo", block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("in",  "input")]
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs):
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        out  = make_message("assistant", "echo", self.block_id)
        return {self.output_nodes[0].node_id: msgs + [out]}

    def _extra_to_dict(self):      return {}
    def _extra_from_dict(self, d): pass


class SlowBlock(BaseBlock):
    """Sleeps briefly — used to test stop_event behaviour."""
    BLOCK_TYPE = "slow_p5"

    def __init__(self, name="Slow", sleep=0.05, block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("in",  "input")]
        self.output_nodes = [make_node("out", "output")]
        self._sleep = sleep

    def run(self, inputs):
        time.sleep(self._sleep)
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        return {self.output_nodes[0].node_id: msgs}

    def _extra_to_dict(self):      return {}
    def _extra_from_dict(self, d): pass


# Register once — safe to call multiple times
for cls in (EchoBlock, SlowBlock):
    try:
        registry.register(cls)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tm(tmp_path, pid="test-pipeline"):
    return TaskManager(pid, tasks_dir=str(tmp_path))


def _connect(pipeline, src, tgt):
    pipeline.add_pipe(ConnectorPipe(
        src.block_id, src.output_nodes[0].node_id,
        tgt.block_id, tgt.input_nodes[0].node_id,
    ))


# ---------------------------------------------------------------------------
# auto_layout
# ---------------------------------------------------------------------------

class TestAutoLayout:
    def test_two_blocks_placed_in_columns(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = EchoBlock(name="B")
        p.add_block(a)
        p.add_block(b)
        _connect(p, a, b)
        pos = auto_layout(p)
        assert len(pos) == 2
        ax, _ = pos[a.block_id]
        bx, _ = pos[b.block_id]
        assert bx > ax, "downstream block should be to the right"

    def test_positioned_blocks_not_overwritten(self):
        p = Pipeline()
        a = UserInputBlock()
        a.canvas_x, a.canvas_y = 500.0, 300.0   # already has a position
        b = EchoBlock()
        p.add_block(a)
        p.add_block(b)
        _connect(p, a, b)
        pos = auto_layout(p)
        assert a.block_id not in pos    # a already positioned — skip it
        assert b.block_id in pos        # b has no position — lay it out

    def test_empty_pipeline(self):
        assert auto_layout(Pipeline()) == {}

    def test_all_positioned_returns_empty(self):
        p = Pipeline()
        a = UserInputBlock(); a.canvas_x = 100.0; a.canvas_y = 100.0
        b = EchoBlock();      b.canvas_x = 400.0; b.canvas_y = 100.0
        p.add_block(a); p.add_block(b)
        _connect(p, a, b)
        assert auto_layout(p) == {}

    def test_parallel_blocks_same_column_different_rows(self):
        p = Pipeline()
        inp = UserInputBlock(name="In")
        spl = SplitterBlock(name="Spl", num_outputs=2)
        b1  = EchoBlock(name="B1")
        b2  = EchoBlock(name="B2")
        for x in (inp, spl, b1, b2):
            p.add_block(x)
        _connect(p, inp, spl)
        p.add_pipe(ConnectorPipe(spl.block_id, spl.output_nodes[0].node_id,
                                 b1.block_id,  b1.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(spl.block_id, spl.output_nodes[1].node_id,
                                 b2.block_id,  b2.input_nodes[0].node_id))
        pos = auto_layout(p)
        b1x, b1y = pos[b1.block_id]
        b2x, b2y = pos[b2.block_id]
        assert b1x == b2x,  "parallel blocks should share a column (same x)"
        assert b1y != b2y,  "parallel blocks should have different rows (different y)"


# ---------------------------------------------------------------------------
# stop_event
# ---------------------------------------------------------------------------

class TestStopEvent:
    def test_pre_set_stop_skips_all_blocks(self, tmp_path):
        p = Pipeline()
        a = UserInputBlock(); a.user_text = "hi"
        b = EchoBlock(name="ShouldSkip")
        p.add_block(a); p.add_block(b)
        _connect(p, a, b)

        stop = threading.Event()
        stop.set()   # set BEFORE the run starts

        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            task_manager=_tm(tmp_path, p.pipeline_id),
            stop_event=stop,
        )
        result = runner.run()
        assert result is False
        assert all(s in ("skipped", "done") for s in runner.status.values())

    def test_pipeline_finishes_without_stop(self, tmp_path):
        p = Pipeline()
        a = UserInputBlock(); a.user_text = "x"
        b = EchoBlock()
        p.add_block(a); p.add_block(b)
        _connect(p, a, b)

        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            task_manager=_tm(tmp_path, p.pipeline_id),
            stop_event=threading.Event(),   # never set
        )
        assert runner.run() is True


# ---------------------------------------------------------------------------
# resume
# ---------------------------------------------------------------------------

class TestResume:
    def test_done_block_not_re_run(self, tmp_path):
        p = Pipeline()
        a = UserInputBlock(name="A"); a.user_text = "hi"
        b = EchoBlock(name="B")
        p.add_block(a); p.add_block(b)
        _connect(p, a, b)

        tm = _tm(tmp_path, p.pipeline_id)
        tm.init_blocks([a.block_id, b.block_id])
        tm.set_status(a.block_id, "done")   # pretend A already ran

        calls = []
        original_run_a = a.run
        def tracked_a(inputs):
            calls.append("A")
            return original_run_a(inputs)
        a.run = tracked_a

        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            task_manager=tm, resume=True,
        )
        runner.run()

        assert "A" not in calls, "Block A was already done — must not re-run"
        assert runner.status[a.block_id] == "done"

    def test_failed_block_reruns_on_resume(self, tmp_path):
        p = Pipeline()
        a = UserInputBlock(name="A"); a.user_text = "hi"
        p.add_block(a)

        tm = _tm(tmp_path, p.pipeline_id)
        tm.init_blocks([a.block_id])
        tm.set_status(a.block_id, "failed", error="previous error")

        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            task_manager=tm, resume=True,
        )
        result = runner.run()
        assert result is True
        assert runner.status[a.block_id] == "done"

    def test_fresh_run_ignores_saved_state(self, tmp_path):
        p = Pipeline()
        a = UserInputBlock(name="A"); a.user_text = "hi"
        p.add_block(a)

        tm = _tm(tmp_path, p.pipeline_id)
        runner = PipelineRunner(
            p, max_retries=0, retry_delay=0,
            task_manager=tm, resume=False,
        )
        assert runner.run() is True
        assert runner.status[a.block_id] == "done"


# ---------------------------------------------------------------------------
# CommandStack + all command types (using a FakeScene stub)
# ---------------------------------------------------------------------------

class FakeScene:
    """Minimal canvas scene stub — enough for command tests without PyQt6."""

    def __init__(self):
        self.pipeline = Pipeline()

    def add_block(self, block):
        self.pipeline.add_block(block)

    def remove_block(self, block_id):
        self.pipeline.remove_block(block_id)

    def add_pipe(self, pipe):
        self.pipeline.add_pipe(pipe)

    def remove_pipe(self, pipe_id):
        self.pipeline.remove_pipe(pipe_id)


class TestCommandStack:
    # ── basic stack behaviour ─────────────────────────────────────────

    def test_push_executes_command(self):
        scene = FakeScene()
        block = EchoBlock(name="X")
        stack = CommandStack()
        stack.push(AddBlockCommand(scene, block))
        assert block.block_id in scene.pipeline.blocks

    def test_undo_reverses_add(self):
        scene = FakeScene()
        block = EchoBlock()
        stack = CommandStack()
        stack.push(AddBlockCommand(scene, block))
        stack.undo()
        assert block.block_id not in scene.pipeline.blocks

    def test_redo_reapplies_after_undo(self):
        scene = FakeScene()
        block = EchoBlock()
        stack = CommandStack()
        stack.push(AddBlockCommand(scene, block))
        stack.undo()
        stack.redo()
        assert block.block_id in scene.pipeline.blocks

    def test_new_push_clears_redo_stack(self):
        scene = FakeScene()
        a = EchoBlock(name="A"); b = EchoBlock(name="B")
        stack = CommandStack()
        stack.push(AddBlockCommand(scene, a))
        stack.undo()
        assert stack.can_redo()
        stack.push(AddBlockCommand(scene, b))
        assert not stack.can_redo(), "new action should clear redo history"

    def test_can_undo_can_redo_flags(self):
        scene = FakeScene()
        stack = CommandStack()
        assert not stack.can_undo()
        assert not stack.can_redo()
        stack.push(AddBlockCommand(scene, EchoBlock()))
        assert stack.can_undo()
        assert not stack.can_redo()
        stack.undo()
        assert not stack.can_undo()
        assert stack.can_redo()

    def test_max_depth_respected(self):
        scene = FakeScene()
        stack = CommandStack(max_depth=3)
        for _ in range(5):
            stack.push(AddBlockCommand(scene, EchoBlock()))
        assert len(stack._undo_stack) == 3

    def test_clear_empties_both_stacks(self):
        scene = FakeScene()
        stack = CommandStack()
        stack.push(AddBlockCommand(scene, EchoBlock()))
        stack.undo()
        stack.clear()
        assert not stack.can_undo()
        assert not stack.can_redo()

    def test_undo_returns_false_when_empty(self):
        assert CommandStack().undo() is False

    def test_redo_returns_false_when_empty(self):
        assert CommandStack().redo() is False

    # ── RemoveBlockCommand ────────────────────────────────────────────

    def test_remove_block_undo_restores_block(self):
        scene = FakeScene()
        block = EchoBlock(name="ToRemove")
        scene.add_block(block)
        stack = CommandStack()
        stack.push(RemoveBlockCommand(scene, block.block_id))
        assert block.block_id not in scene.pipeline.blocks
        stack.undo()
        assert block.block_id in scene.pipeline.blocks

    def test_remove_block_undo_restores_connected_pipes(self):
        scene = FakeScene()
        a = EchoBlock(name="A"); b = EchoBlock(name="B")
        scene.add_block(a); scene.add_block(b)
        pipe = ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                             b.block_id, b.input_nodes[0].node_id)
        scene.add_pipe(pipe)
        stack = CommandStack()
        stack.push(RemoveBlockCommand(scene, a.block_id))
        assert pipe.pipe_id not in scene.pipeline.pipes
        stack.undo()
        assert a.block_id in scene.pipeline.blocks
        assert pipe.pipe_id in scene.pipeline.pipes

    # ── AddPipeCommand / RemovePipeCommand ────────────────────────────

    def test_add_pipe_undo_removes_pipe(self):
        scene = FakeScene()
        a = EchoBlock(name="A"); b = EchoBlock(name="B")
        scene.add_block(a); scene.add_block(b)
        pipe = ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                             b.block_id, b.input_nodes[0].node_id)
        stack = CommandStack()
        stack.push(AddPipeCommand(scene, pipe))
        assert pipe.pipe_id in scene.pipeline.pipes
        stack.undo()
        assert pipe.pipe_id not in scene.pipeline.pipes

    def test_remove_pipe_undo_restores_pipe(self):
        scene = FakeScene()
        a = EchoBlock(name="A"); b = EchoBlock(name="B")
        scene.add_block(a); scene.add_block(b)
        pipe = ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                             b.block_id, b.input_nodes[0].node_id)
        scene.add_pipe(pipe)
        stack = CommandStack()
        stack.push(RemovePipeCommand(scene, pipe.pipe_id))
        assert pipe.pipe_id not in scene.pipeline.pipes
        stack.undo()
        assert pipe.pipe_id in scene.pipeline.pipes

    # ── DuplicateBlockCommand ─────────────────────────────────────────

    def test_duplicate_creates_second_block(self):
        scene = FakeScene()
        original = EchoBlock(name="Orig")
        original.canvas_x = 100.0; original.canvas_y = 50.0
        scene.add_block(original)
        stack = CommandStack()
        cmd = DuplicateBlockCommand(scene, original.block_id)
        stack.push(cmd)
        assert len(scene.pipeline.blocks) == 2

    def test_duplicate_offsets_position(self):
        scene = FakeScene()
        original = EchoBlock(); original.canvas_x = 100.0; original.canvas_y = 50.0
        scene.add_block(original)
        cmd = DuplicateBlockCommand(scene, original.block_id, offset=(20, 20))
        cmd.execute()
        new_id = next(bid for bid in scene.pipeline.blocks if bid != original.block_id)
        dup = scene.pipeline.blocks[new_id]
        assert dup.canvas_x == 120.0
        assert dup.canvas_y == 70.0

    def test_duplicate_has_unique_block_id(self):
        scene = FakeScene()
        original = EchoBlock(); scene.add_block(original)
        cmd = DuplicateBlockCommand(scene, original.block_id)
        cmd.execute()
        ids = list(scene.pipeline.blocks.keys())
        assert len(ids) == len(set(ids)), "all block IDs must be unique"

    def test_duplicate_has_unique_node_ids(self):
        scene = FakeScene()
        original = EchoBlock(); scene.add_block(original)
        cmd = DuplicateBlockCommand(scene, original.block_id)
        cmd.execute()
        new_id = next(bid for bid in scene.pipeline.blocks if bid != original.block_id)
        dup = scene.pipeline.blocks[new_id]
        orig_nodes = {n.node_id for n in original.input_nodes + original.output_nodes}
        dup_nodes  = {n.node_id for n in dup.input_nodes  + dup.output_nodes}
        assert orig_nodes.isdisjoint(dup_nodes), "duplicated node IDs must be unique"

    def test_duplicate_undo_removes_copy(self):
        scene = FakeScene()
        original = EchoBlock(); scene.add_block(original)
        stack = CommandStack()
        stack.push(DuplicateBlockCommand(scene, original.block_id))
        assert len(scene.pipeline.blocks) == 2
        stack.undo()
        assert len(scene.pipeline.blocks) == 1
        assert original.block_id in scene.pipeline.blocks
