#!/usr/bin/env python3
"""
test_integration.py — Full backend integration test. No LLM call needed.

This script verifies the complete lifecycle of a pipeline:

  1.  Settings         — load, read, write, reset
  2.  Build            — assemble a pipeline with all five block types
  3.  Save             — persist to data/pipelines/
  4.  Load             — reload from disk into a fresh Python object
  5.  Field fidelity   — every block config, pipe, and node ID survived
  6.  Run              — execute through the runner using fake blocks
  7.  Message flow     — output messages carry the right content
  8.  Task lifecycle   — task file created, updated, cleaned up on success
  9.  Resume detection — mark a block failed, confirm resume flag is set
  10. Cleanup          — temp files removed

Run with:
    python test_integration.py

Expected output: all steps print a green ✓. Any ✗ means a bug exists
in the layer described — check the error message for details.
"""

import sys
import os
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ── Helpers ──────────────────────────────────────────────────────────────────

PASS = 0
FAIL = 0

def _sep(label: str = "") -> None:
    width = 64
    line = f"── {label} " + "─" * max(0, width - len(label) - 4) if label else "─" * width
    print(f"\n{line}")

def ok(msg: str) -> None:
    global PASS
    PASS += 1
    print(f"  ✓  {msg}")

def fail(msg: str, err: Exception | str = "") -> None:
    global FAIL
    FAIL += 1
    detail = f"\n       {type(err).__name__}: {err}" if isinstance(err, Exception) else (f"\n       {err}" if err else "")
    print(f"  ✗  {msg}{detail}")

def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        ok(label)
    else:
        fail(label, detail)

# Temporary directories so we never pollute real data/
TMP = tempfile.mkdtemp(prefix="ah_integration_")
TMP_PIPELINES = os.path.join(TMP, "pipelines")
TMP_TASKS     = os.path.join(TMP, "tasks")
TMP_SETTINGS  = os.path.join(TMP, "settings.json")
os.makedirs(TMP_PIPELINES, exist_ok=True)
os.makedirs(TMP_TASKS,     exist_ok=True)

# ── Imports ───────────────────────────────────────────────────────────────────
_sep("Importing modules")
try:
    from harness_data.settings import Settings, DEFAULTS
    from harness_data import pipeline_store as store
    from harness_core.message import make_message, make_node, Message
    from harness_core.blocks.base_block import BaseBlock
    from harness_core.blocks.user_input_block import UserInputBlock
    from harness_core.blocks.agent_block import AgentBlock
    from harness_core.blocks.splitter_block import SplitterBlock
    from harness_core.blocks.combine_block import CombineBlock
    from harness_core.blocks.connector_pipe import ConnectorPipe
    from harness_core.pipeline import Pipeline
    from harness_core.runner import PipelineRunner, RunnerError
    from harness_core.task_manager import TaskManager
    from harness_core.graph import validate_pipeline, topological_sort
    ok("All modules imported")
except Exception as e:
    fail("Import failed", e)
    print("\nCannot continue — fix imports first.")
    sys.exit(1)

# ── Fake block (no LLM needed) ────────────────────────────────────────────────

class EchoBlock(BaseBlock):
    """Passes input through, appending a tag so we can trace the path."""
    BLOCK_TYPE = "echo"

    def __init__(self, name="Echo", tag="", block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("in",  "input")]
        self.output_nodes = [make_node("out", "output")]
        self.tag = tag

    def run(self, inputs):
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        out  = make_message("assistant", f"[{self.tag or self.name}]", self.block_id)
        return {self.output_nodes[0].node_id: list(msgs) + [out]}

    def _extra_to_dict(self):   return {"tag": self.tag}
    def _extra_from_dict(self, d): self.tag = d.get("tag", "")

# Register it so pipeline_store.load() can reconstruct it
import harness_core.block_registry as registry
registry.register(EchoBlock)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — Settings
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 1: Settings")

try:
    s = Settings.load(TMP_SETTINGS)
    check("Default endpoint_url correct",    s.endpoint_url    == DEFAULTS["endpoint_url"])
    check("Default model_name correct",      s.model_name      == DEFAULTS["model_name"])
    check("Default max_retries correct",     s.max_retries     == DEFAULTS["max_retries"])
    check("Default retry_delay is float",    isinstance(s.retry_delay, float))
    check("Default stop_on_failure is bool", isinstance(s.stop_on_failure, bool))
    check("Default theme is 'dark'",         s.theme           == "dark")

    s.set("model_name", "llama-3-test")
    s2 = Settings.load(TMP_SETTINGS)
    check("set() persists to disk",          s2.model_name     == "llama-3-test")

    s.set_many({"max_retries": 7, "theme": "light"})
    s3 = Settings.load(TMP_SETTINGS)
    check("set_many() persists both values", s3.max_retries == 7 and s3.theme == "light")

    s.reset_to_defaults()
    check("reset_to_defaults() restores model_name",
          s.model_name == DEFAULTS["model_name"])

    s.set("future_key", "future_value")
    check("Unknown key accepted (forward-compat)", s.get("future_key") == "future_value")
    check("Unknown key with fallback",             s.get("no_such_key", "fb") == "fb")

except Exception as e:
    fail("Settings step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — Build pipeline with all block types
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 2: Build pipeline (all block types)")

try:
    # UserInput → Splitter → [EchoA, EchoB] → Combine → Agent
    user_b  = UserInputBlock(name="Input")
    user_b.user_text = "integration test message"
    user_b.canvas_x, user_b.canvas_y = 100.0, 200.0

    spl     = SplitterBlock(name="Splitter", num_outputs=2)
    spl.canvas_x, spl.canvas_y = 300.0, 200.0

    echo_a  = EchoBlock(name="EchoA", tag="branch-A")
    echo_b  = EchoBlock(name="EchoB", tag="branch-B")

    cmb     = CombineBlock(name="Combine", num_inputs=2)

    agent_b = AgentBlock(name="Agent")
    agent_b.system_prompt  = "Be concise."
    agent_b.context_policy = "last_n"
    agent_b.context_n      = 5
    agent_b.model_name     = "test-model"
    agent_b.canvas_x, agent_b.canvas_y = 700.0, 200.0

    pipeline = Pipeline(name="Integration Test Pipeline")
    for b in [user_b, spl, echo_a, echo_b, cmb, agent_b]:
        pipeline.add_block(b)

    def wire(src, tgt, src_idx=0, tgt_idx=0):
        pipeline.add_pipe(ConnectorPipe(
            source_block_id=src.block_id,
            source_node_id =src.output_nodes[src_idx].node_id,
            target_block_id=tgt.block_id,
            target_node_id =tgt.input_nodes[tgt_idx].node_id,
        ))

    wire(user_b,  spl)
    wire(spl,     echo_a, src_idx=0)
    wire(spl,     echo_b, src_idx=1)
    wire(echo_a,  cmb,    tgt_idx=0)
    wire(echo_b,  cmb,    tgt_idx=1)
    wire(cmb,     agent_b)

    check("Pipeline has 6 blocks",  len(pipeline.blocks) == 6)
    check("Pipeline has 6 pipes",   len(pipeline.pipes)  == 6)

    errs = validate_pipeline(pipeline)
    check("Pipeline validates with no errors", errs == [], str(errs))

    order = topological_sort(pipeline)
    check("Topological sort includes all 6 blocks", len(order) == 6)
    check("user_input runs before splitter",
          order.index(user_b.block_id) < order.index(spl.block_id))
    check("splitter runs before echo blocks",
          order.index(spl.block_id) < order.index(echo_a.block_id) and
          order.index(spl.block_id) < order.index(echo_b.block_id))
    check("echo blocks run before combine",
          order.index(echo_a.block_id) < order.index(cmb.block_id) and
          order.index(echo_b.block_id) < order.index(cmb.block_id))
    check("combine runs before agent",
          order.index(cmb.block_id) < order.index(agent_b.block_id))

except Exception as e:
    fail("Build step crashed", e)
    pipeline = None

# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — Save to disk
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 3: Save pipeline to disk")

# We monkeypatch pipeline_store to write to TMP instead of data/pipelines
original_pipelines_dir = store.PIPELINES_DIR
original_index_file    = store.INDEX_FILE
store.PIPELINES_DIR = TMP_PIPELINES
store.INDEX_FILE    = os.path.join(TMP_PIPELINES, "index.json")

saved_path = None
try:
    saved_path = store.save(pipeline)
    check("save() returns a file path",          isinstance(saved_path, str))
    check("pipeline JSON file exists on disk",   os.path.exists(saved_path))
    check("index file created",
          os.path.exists(store.INDEX_FILE))
    check("pipeline appears in list_pipelines()",
          any(e["pipeline_id"] == pipeline.pipeline_id
              for e in store.list_pipelines()))

    import json as _json
    with open(saved_path) as f:
        raw = _json.load(f)
    check("JSON has 'blocks' key",    "blocks" in raw)
    check("JSON has 'pipes'  key",    "pipes"  in raw)
    check("JSON has 6 blocks",        len(raw["blocks"]) == 6)
    check("JSON has 6 pipes",         len(raw["pipes"])  == 6)
    check("canvas_x persisted for agent_block",
          any(b.get("canvas_x") == 700.0 for b in raw["blocks"]))

except Exception as e:
    fail("Save step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 4+5 — Load from disk and verify field fidelity
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 4+5: Load from disk and verify field fidelity")

loaded = None
try:
    loaded = store.load(pipeline.pipeline_id)

    check("Loaded pipeline has correct ID",   loaded.pipeline_id == pipeline.pipeline_id)
    check("Loaded pipeline has correct name", loaded.name        == pipeline.name)
    check("Loaded pipeline has 6 blocks",     len(loaded.blocks) == 6)
    check("Loaded pipeline has 6 pipes",      len(loaded.pipes)  == 6)

    # Block types
    loaded_types = {b.BLOCK_TYPE for b in loaded.blocks.values()}
    for t in ["user_input", "splitter", "echo", "combine", "agent"]:
        check(f"Block type '{t}' present after load", t in loaded_types)

    # Agent config round-trip
    loaded_agent = next(b for b in loaded.blocks.values() if b.BLOCK_TYPE == "agent")
    check("agent system_prompt survived",    loaded_agent.system_prompt  == "Be concise.")
    check("agent context_policy survived",   loaded_agent.context_policy == "last_n")
    check("agent context_n survived",        loaded_agent.context_n      == 5)
    check("agent model_name survived",       loaded_agent.model_name     == "test-model")
    check("agent canvas_x survived",         loaded_agent.canvas_x       == 700.0)
    check("agent canvas_y survived",         loaded_agent.canvas_y       == 200.0)

    # UserInput config round-trip
    loaded_user = next(b for b in loaded.blocks.values() if b.BLOCK_TYPE == "user_input")
    check("user_text survived save/load",    loaded_user.user_text == "integration test message")
    check("user canvas_x survived",          loaded_user.canvas_x  == 100.0)

    # Node IDs round-trip — every original node_id must be present after load
    original_node_ids = {
        n.node_id
        for b in pipeline.blocks.values()
        for n in b.input_nodes + b.output_nodes
    }
    loaded_node_ids = {
        n.node_id
        for b in loaded.blocks.values()
        for n in b.input_nodes + b.output_nodes
    }
    check("All node IDs preserved",          original_node_ids == loaded_node_ids)

    # Pipe endpoints round-trip
    original_pipes = {
        (p.source_block_id, p.source_node_id, p.target_block_id, p.target_node_id)
        for p in pipeline.pipes.values()
    }
    loaded_pipes = {
        (p.source_block_id, p.source_node_id, p.target_block_id, p.target_node_id)
        for p in loaded.pipes.values()
    }
    check("All pipe endpoints preserved",    original_pipes == loaded_pipes)

    # Splitter output count
    loaded_spl = next(b for b in loaded.blocks.values() if b.BLOCK_TYPE == "splitter")
    check("Splitter has 2 output nodes",     len(loaded_spl.output_nodes) == 2)

    # Combine input count
    loaded_cmb = next(b for b in loaded.blocks.values() if b.BLOCK_TYPE == "combine")
    check("Combine has 2 input nodes",       len(loaded_cmb.input_nodes) == 2)

except Exception as e:
    fail("Load/fidelity step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 6+7 — Run loaded pipeline and check message flow
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 6+7: Run loaded pipeline and check message flow")

# AgentBlock will try to call LM Studio — replace it with an EchoBlock
# by swapping the block object in the loaded pipeline before running.
# This keeps the graph structure intact but avoids any network call.
if loaded is not None:
    try:
        loaded_agent_id = next(
            bid for bid, b in loaded.blocks.items() if b.BLOCK_TYPE == "agent"
        )
        # Build a replacement EchoBlock wired to the same pipes
        stub_agent = EchoBlock(
            name    = "AgentStub",
            tag     = "agent-stub",
            block_id= loaded_agent_id,   # reuse same ID so pipes still connect
        )
        # Restore the same input/output nodes so pipes still fit
        stub_agent.input_nodes  = loaded.blocks[loaded_agent_id].input_nodes
        stub_agent.output_nodes = loaded.blocks[loaded_agent_id].output_nodes
        loaded.blocks[loaded_agent_id] = stub_agent

        status_log: list[tuple[str, str]] = []
        def on_status(block_id, status, error):
            name = loaded.blocks.get(block_id, type("X",(),{"name":"?"})()).name
            status_log.append((name, status))

        tm = TaskManager(
            pipeline_id  = loaded.pipeline_id,
            pipeline_name= loaded.name,
            tasks_dir    = TMP_TASKS,
        )
        runner = PipelineRunner(
            pipeline       = loaded,
            max_retries    = 0,
            retry_delay    = 0.0,
            stop_on_failure= True,
            on_status      = on_status,
            task_manager   = tm,
        )
        success = runner.run()

        check("runner.run() returns True",       success is True)
        check("All 6 blocks reached 'done'",
              all(s == "done" for s in runner.status.values()))

        # Message flow — collect output from the stub agent (terminal block)
        final_msgs = runner._get_block_output(loaded_agent_id)
        contents   = [m.content for m in final_msgs]

        check("Original user text in final output",
              "integration test message" in contents)
        check("Branch-A tag present in final output",
              any("[branch-A]" in c for c in contents))
        check("Branch-B tag present in final output",
              any("[branch-B]" in c for c in contents))
        check("Agent stub tag present in final output",
              any("[agent-stub]" in c for c in contents))

        # Status callback fired for every block
        done_names = {name for name, status in status_log if status == "done"}
        check("on_status callback fired 'done' for all blocks",
              len(done_names) == 6)

    except Exception as e:
        fail("Run step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 8 — Task file lifecycle
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 8: Task file lifecycle")

try:
    # After a successful run, task file should have been cleaned up
    task_file = os.path.join(TMP_TASKS, f"{loaded.pipeline_id}.task.json")
    check("Task file cleaned up after successful run",
          not os.path.exists(task_file))

    # Manually run and inspect mid-flight state
    tm2 = TaskManager(
        pipeline_id  = "lifecycle-test",
        pipeline_name= "lifecycle",
        tasks_dir    = TMP_TASKS,
    )
    tm2.init_blocks(["b1", "b2", "b3"])
    tm2.set_status("b1", "done")
    tm2.set_status("b2", "running")

    check("Task file created on first save",
          os.path.exists(os.path.join(TMP_TASKS, "lifecycle-test.task.json")))
    check("is_incomplete() True while b2 is running",
          tm2.is_incomplete())
    check("completed_block_ids() returns only b1",
          tm2.completed_block_ids() == ["b1"])

    summary = tm2.summary()
    check("Summary counts: 1 done, 1 running, 1 pending",
          summary.get("done") == 1 and
          summary.get("running") == 1 and
          summary.get("pending") == 1)

    # Persist and reload
    tm3 = TaskManager.load("lifecycle-test", tasks_dir=TMP_TASKS)
    check("Task state survives disk round-trip",
          tm3.get_status("b1") == "done" and tm3.get_status("b2") == "running")

except Exception as e:
    fail("Task lifecycle step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 9 — Resume detection
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 9: Resume detection")

try:
    tm_resume = TaskManager(
        pipeline_id  = "resume-test",
        pipeline_name= "resume",
        tasks_dir    = TMP_TASKS,
    )
    tm_resume.init_blocks(["a", "b", "c"])
    tm_resume.set_status("a", "done")
    tm_resume.set_status("b", "failed", error="Simulated crash")
    tm_resume.set_status("c", "skipped")

    check("has_incomplete_task() True when a block failed",
          TaskManager.has_incomplete_task("resume-test", tasks_dir=TMP_TASKS))

    loaded_resume = TaskManager.load("resume-test", tasks_dir=TMP_TASKS)
    check("Failed block's error message persisted",
          loaded_resume.get_error("b") == "Simulated crash")
    check("Completed blocks identified correctly",
          loaded_resume.completed_block_ids() == ["a"])
    check("init_blocks preserves 'done' status (resume-safe)",
          (lambda tm: (tm.init_blocks(["a", "b", "c"]), tm.get_status("a") == "done")[1])(loaded_resume))

    # Mark all done and check has_incomplete flips
    tm_resume.set_status("b", "done")
    tm_resume.set_status("c", "done")
    check("has_incomplete_task() False when all done",
          not TaskManager.has_incomplete_task("resume-test", tasks_dir=TMP_TASKS))

    TaskManager.clear("resume-test", tasks_dir=TMP_TASKS)
    check("clear() removes task file",
          TaskManager.load("resume-test", tasks_dir=TMP_TASKS) is None)

except Exception as e:
    fail("Resume detection step crashed", e)

# ─────────────────────────────────────────────────────────────────────────────
# STEP 10 — Cleanup
# ─────────────────────────────────────────────────────────────────────────────
_sep("Step 10: Cleanup")

# Restore pipeline_store to real dirs
store.PIPELINES_DIR = original_pipelines_dir
store.INDEX_FILE    = original_index_file

try:
    shutil.rmtree(TMP)
    check("Temp directory removed cleanly", not os.path.exists(TMP))
except Exception as e:
    fail("Cleanup failed", e)

# ─────────────────────────────────────────────────────────────────────────────
# Final report
# ─────────────────────────────────────────────────────────────────────────────
_sep()
total = PASS + FAIL
print(f"\n  Results: {PASS}/{total} checks passed", end="")
if FAIL == 0:
    print("  🎉  All checks passed — Phase 3 complete.\n")
else:
    print(f"  ⚠️   {FAIL} check(s) failed — see ✗ lines above.\n")
    sys.exit(1)
