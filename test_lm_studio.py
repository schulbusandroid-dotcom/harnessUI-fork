#!/usr/bin/env python3
"""
test_lm_studio.py — End-to-end smoke test for the LM Studio connection.

Usage
-----
    python test_lm_studio.py <your message here>

Example
-------
    python test_lm_studio.py "What is the capital of France?"

Run from inside the agent_harness folder (where main.py lives):
    python test_lm_studio.py "hello"
"""

import sys
import os

# ── Bootstrap: put the project root on sys.path ──────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
os.chdir(_HERE)
# ── End bootstrap ─────────────────────────────────────────────────────────────

ENDPOINT_URL  = "http://localhost:1234/v1"
MODEL_NAME    = "local-model"
SYSTEM_PROMPT = "You are a helpful assistant. Keep your answers concise."


def _sep(label=""):
    width = 62
    if label:
        print("\n---- {} {}".format(label, "-" * max(0, width - len(label) - 6)))
    else:
        print("-" * width)

def _ok(msg):   print("  OK    {}".format(msg))
def _warn(msg): print("  WARN  {}".format(msg))
def _fail(step, detail=""):
    print("\n  FAIL  {}".format(step))
    if detail:
        print("        {}".format(detail))
    sys.exit(1)


# ── Argument check ────────────────────────────────────────────────────────────
if len(sys.argv) < 2:
    print(__doc__)
    print("ERROR: No message provided.")
    print("Usage: python test_lm_studio.py \"your message here\"")
    sys.exit(1)

user_text = " ".join(sys.argv[1:])

print()
_sep("Agent Harness -- LM Studio End-to-End Test")
print("  Project root : {}".format(_HERE))
print("  Python       : {}".format(sys.version.split()[0]))
print("  Endpoint     : {}".format(ENDPOINT_URL))
print("  Message      : {!r}".format(user_text))
_sep()


# ── Step 0: File structure check ─────────────────────────────────────────────
_sep("Step 0: Checking project file structure")

REQUIRED_FILES = [
    "harness_core/__init__.py",
    "harness_core/message.py",
    "harness_core/pipeline.py",
    "harness_core/graph.py",
    "harness_core/runner.py",
    "harness_core/task_manager.py",
    "harness_core/block_registry.py",
    "harness_core/blocks/__init__.py",
    "harness_core/blocks/base_block.py",
    "harness_core/blocks/agent_block.py",
    "harness_core/blocks/user_input_block.py",
    "harness_core/blocks/splitter_block.py",
    "harness_core/blocks/combine_block.py",
    "harness_core/blocks/connector_pipe.py",
]

missing = []
for rel in REQUIRED_FILES:
    full = os.path.join(_HERE, rel)
    display = rel.replace("/", os.sep)
    if os.path.exists(full):
        _ok(display)
    else:
        print("  MISS  {}".format(display))
        missing.append(rel)

if missing:
    print("\n  {} required file(s) are missing.".format(len(missing)))
    print("  Make sure you are running from inside the agent_harness folder.")
    sys.exit(1)
else:
    _ok("All required files present")


# ── Step 1: imports ───────────────────────────────────────────────────────────
_sep("Step 1: Importing core modules")
try:
    from harness_core.message import Message, make_message, make_node, messages_to_api
    from harness_core.blocks.user_input_block import UserInputBlock
    from harness_core.blocks.agent_block import AgentBlock
    from harness_core.blocks.connector_pipe import ConnectorPipe
    from harness_core.pipeline import Pipeline
    from harness_core.runner import PipelineRunner
    from harness_core.task_manager import TaskManager
    _ok("All harness_core modules imported")
except Exception as e:
    _fail("imports", "{}: {}".format(type(e).__name__, e))


# ── Step 2: Message construction ──────────────────────────────────────────────
_sep("Step 2: Building Message object")
try:
    msg = make_message(role="user", content=user_text, source_block="test")
    assert msg.role == "user"
    assert msg.content == user_text
    assert msg.message_id
    _ok("Message created  id={}  role={!r}".format(msg.message_id[:8], msg.role))
    _ok("to_api_dict() -> {}".format(msg.to_api_dict()))
except Exception as e:
    _fail("Message construction", "{}: {}".format(type(e).__name__, e))


# ── Step 3: Pipeline assembly ─────────────────────────────────────────────────
_sep("Step 3: Assembling pipeline  [UserInput -> Agent]")
try:
    user_block = UserInputBlock(name="User Input")
    user_block.user_text = user_text

    agent_block = AgentBlock(name="LM Studio Agent")
    agent_block.endpoint_url  = ENDPOINT_URL
    agent_block.model_name    = MODEL_NAME
    agent_block.system_prompt = SYSTEM_PROMPT
    agent_block.context_policy = "all"

    pipe = ConnectorPipe(
        source_block_id=user_block.block_id,
        source_node_id =user_block.output_nodes[0].node_id,
        target_block_id=agent_block.block_id,
        target_node_id =agent_block.input_nodes[0].node_id,
    )

    pipeline = Pipeline(name="LM Studio Test Pipeline")
    pipeline.add_block(user_block)
    pipeline.add_block(agent_block)
    pipeline.add_pipe(pipe)

    _ok("Pipeline created  id={}".format(pipeline.pipeline_id[:8]))
    _ok("Blocks : {}".format([b.name for b in pipeline.blocks.values()]))
    _ok("Pipes  : {}".format(len(pipeline.pipes)))
except Exception as e:
    _fail("pipeline assembly", "{}: {}".format(type(e).__name__, e))


# ── Step 4: Serialisation round-trip ─────────────────────────────────────────
_sep("Step 4: Serialisation round-trip (to_dict -> from_dict)")
try:
    d = pipeline.to_dict()
    pipeline2 = Pipeline.from_dict(d)
    assert pipeline2.pipeline_id == pipeline.pipeline_id
    assert len(pipeline2.blocks) == len(pipeline.blocks)
    assert len(pipeline2.pipes)  == len(pipeline.pipes)
    pipeline2.blocks[user_block.block_id].user_text = user_text
    _ok("Pipeline serialises and deserialises cleanly")
    _ok("Block types: {}".format([b.BLOCK_TYPE for b in pipeline2.blocks.values()]))
except Exception as e:
    _fail("serialisation round-trip", "{}: {}".format(type(e).__name__, e))


# ── Step 5: Runner execution (calls LM Studio) ────────────────────────────────
_sep("Step 5: Running pipeline  (calling LM Studio -- please wait...)")

import tempfile
tasks_tmp = tempfile.mkdtemp(prefix="ah_test_tasks_")
tm = TaskManager(
    pipeline_id  =pipeline.pipeline_id,
    pipeline_name=pipeline.name,
    tasks_dir    =tasks_tmp,
)

status_log = []

def on_status(block_id, status, error):
    name   = pipeline.blocks.get(block_id, type("X", (), {"name": "?"})()).name
    symbol = {"running": ">>", "done": "OK", "failed": "!!", "skipped": "--"}.get(status, " .")
    suffix = "  <- {}".format(error) if error else ""
    print("    {}  {:<22} [{}]{}".format(symbol, name, status, suffix))
    status_log.append((name, status))

runner = PipelineRunner(
    pipeline       =pipeline,
    max_retries    =1,
    retry_delay    =0.5,
    stop_on_failure=True,
    on_status      =on_status,
    task_manager   =tm,
)

try:
    success = runner.run()
except Exception as e:
    _fail("runner.run()", "{}: {}".format(type(e).__name__, e))


# ── Step 6: Results ───────────────────────────────────────────────────────────
_sep("Step 6: Results")

if not success:
    failed = [bid for bid, s in runner.status.items() if s == "failed"]
    for bid in failed:
        name = pipeline.blocks[bid].name
        err  = runner.get_error(bid)
        print("\n  FAIL  Block '{}' failed:".format(name))
        print("        {}".format(err))
    print("\n  Common causes:")
    print("  - LM Studio is not running  ->  open LM Studio and start the server")
    print("  - Wrong endpoint            ->  check ENDPOINT_URL = {!r}".format(ENDPOINT_URL))
    print("  - No model loaded           ->  load a model in LM Studio first")
    sys.exit(1)

results = runner.results()
agent_output = results.get(agent_block.block_id, [])
reply = next(
    (m for m in reversed(agent_output) if m.role == "assistant"),
    None,
)

_sep("Full message trace")
for m in agent_output:
    role_label = {"user": "USER     ", "assistant": "ASSISTANT", "system": "SYSTEM   "}.get(m.role, m.role)
    print("  [{}]  {}".format(role_label, m.content.replace("\n", " ")))

_sep("LLM Reply")
if reply:
    print()
    print(reply.content)
    print()
    _ok("Test PASSED -- LM Studio responded successfully")
else:
    print("  WARNING: No assistant reply found in output.")

_sep()
print("  Status summary: {}".format(runner.task_manager.summary()))
print()
