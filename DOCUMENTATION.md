# Agent Harness — Project Documentation

**Version:** 0.5.0  
**Language:** Python 3.11+  
**UI Framework:** PyQt6  
**LLM Backend:** Any OpenAI-compatible endpoint (tested with LM Studio)

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [What It Does](#2-what-it-does)
3. [Architecture](#3-architecture)
4. [File Directory](#4-file-directory)
5. [Package: harness_core](#5-package-harness_core)
6. [Package: harness_data](#6-package-harness_data)
7. [Package: harness_ui](#7-package-harness_ui)
8. [Test Files](#8-test-files)
9. [Data Formats](#9-data-formats)
10. [How to Extend the System](#10-how-to-extend-the-system)
11. [Development History](#11-development-history)
12. [Running the Project](#12-running-the-project)

---

## 1. Project Overview

Agent Harness is a desktop application for visually designing, connecting, and running multi-agent LLM pipelines. It provides a drag-and-drop canvas where you assemble blocks (LLM agents, input sources, splitters, combiners) and draw wires between them to define how data flows. When you press Run, the pipeline executes in a background thread — calling your local LM Studio instance for each agent block — while the UI shows live status for every block.

Pipelines are saved as plain JSON files and can be reloaded, resumed after interruption, and extended by adding new block types in a single Python file.

---

## 2. What It Does

- **Visual pipeline editor** — drag blocks onto a canvas, connect them with pipes by clicking nodes, pan and zoom the canvas, move blocks around
- **Five built-in block types** — user input, LLM agent, splitter (fan-out), combiner (fan-in), and connector pipes
- **Live execution** — runs the pipeline in a background thread with per-block status updates shown in real time on both the canvas and the run panel
- **Retry and resume** — failed blocks are retried a configurable number of times; interrupted pipelines can be resumed from where they left off
- **Undo / redo** — every canvas action (add block, remove block, draw pipe, delete, duplicate) is reversible with Ctrl+Z / Ctrl+Shift+Z
- **Block duplication** — Ctrl+D duplicates the selected block with all its config, new IDs, and offset position
- **Settings dialog** — endpoint URL, model name, retry count, retry delay, stop-on-failure flag
- **Persistent storage** — pipelines saved as JSON; task state saved between runs; settings saved to settings.json
- **Auto-layout** — blocks without a saved position are automatically arranged in execution-order columns when a pipeline is loaded

---

## 3. Architecture

The project is split into three packages with a strict separation of concerns:

```
harness_core/   All pipeline logic. No UI imports anywhere in here.
harness_data/   Persistence layer. Reads/writes JSON files only.
harness_ui/     All PyQt6 code. Imports from harness_core and harness_data,
                but harness_core never imports from harness_ui.
```

The data flow between layers:

```
User action (click)
    → harness_ui  (canvas / panels)
        → harness_core  (pipeline, runner, commands)
            → harness_data  (pipeline_store, settings, task_manager)
                → disk (JSON files)
```

Communication going the other direction (runner → UI) uses Qt signals, never direct calls, so the background thread never touches Qt objects directly.

---

## 4. File Directory

```
agent_harness/
│
├── main.py                          Entry point. Run: python main.py
├── conftest.py                      pytest configuration (path fix + collect_ignore)
├── pyproject.toml                   Package metadata, pytest config
├── requirements.txt                 pip dependencies (PyQt6, openai)
├── DOCUMENTATION.md                 This file
├── README.md                        Quick-start guide
├── CHANGELOG.md                     Per-phase change history
│
├── test_lm_studio.py                Manual end-to-end LM Studio smoke test
│                                    Usage: python test_lm_studio.py "your message"
├── test_integration.py              Full backend integration test (no LLM needed)
│                                    Usage: python test_integration.py
│
├── harness_core/                    Pipeline engine — no UI code
│   ├── __init__.py
│   ├── message.py                   Message and Node dataclasses + helpers
│   ├── block_registry.py            Maps type strings to block classes
│   ├── pipeline.py                  Pipeline container (blocks + pipes)
│   ├── graph.py                     Topological sort, validation, auto-layout
│   ├── runner.py                    Execution engine with retries and stop/resume
│   ├── run_thread.py                QThread wrapper for background execution
│   ├── task_manager.py              Persists execution state to disk
│   ├── commands.py                  Undo/redo command pattern
│   └── blocks/
│       ├── __init__.py
│       ├── base_block.py            Abstract base class for all block types
│       ├── connector_pipe.py        Wire between two nodes; carries Messages
│       ├── user_input_block.py      Injects user text into a pipeline
│       ├── agent_block.py           Calls an LLM via OpenAI-compatible API
│       ├── splitter_block.py        Copies one input to N outputs
│       └── combine_block.py         Merges N inputs into one output
│
├── harness_data/                    Persistence layer
│   ├── __init__.py
│   ├── settings.py                  Settings read/write (settings.json)
│   ├── pipeline_store.py            Save/load pipelines as JSON files
│   ├── pipelines/                   Saved pipeline JSON files
│   │   └── index.json               Index of all known pipelines
│   └── tasks/                       Task state files (one per incomplete run)
│
├── harness_ui/                      PyQt6 interface — no business logic
│   ├── __init__.py
│   ├── main_window.py               Top-level window, toolbar, run flow
│   ├── canvas/
│   │   ├── __init__.py
│   │   ├── canvas_scene.py          QGraphicsScene — owns all visual items
│   │   ├── canvas_view.py           QGraphicsView — pan, zoom, keyboard
│   │   ├── block_item.py            Draggable block rectangle
│   │   ├── node_item.py             Connection dot on block edge
│   │   └── pipe_item.py             Bézier curve between two nodes
│   └── panels/
│       ├── __init__.py
│       ├── block_sidebar.py         Left panel: block type buttons
│       ├── block_editor.py          Left panel: selected block properties
│       ├── task_panel.py            Right panel: run controls and status
│       └── settings_dialog.py       Modal settings form
│
└── tests/                           pytest test suite (141 tests)
    ├── __init__.py
    ├── test_message.py              Message and Node dataclasses (18 tests)
    ├── test_blocks.py               All five block types (22 tests)
    ├── test_pipeline.py             Pipeline graph operations + store (11 tests)
    ├── test_graph.py                Topological sort, layers, validation (16 tests)
    ├── test_runner.py               Execution, retries, failure propagation (13 tests)
    ├── test_task_manager.py         State persistence and resume logic (17 tests)
    ├── test_settings.py             Settings load/save/reset (16 tests)
    └── test_phase5_core.py          auto_layout, stop_event, resume, commands (28 tests)
```

---

## 5. Package: harness_core

### harness_core/message.py

The single source of truth for the two fundamental data structures. Every part of the system that creates or reads message data imports from here.

**Class `Message` (dataclass)**

One unit of content travelling through a ConnectorPipe.

| Field | Type | Default | Description |
|---|---|---|---|
| `role` | str | required | `"user"`, `"assistant"`, or `"system"` — validated on creation |
| `content` | str | required | The text payload |
| `source_block` | str | `""` | block_id of the block that produced this message |
| `timestamp` | str | auto | ISO-8601 UTC string, set at creation time |
| `tags` | list[str] | `[]` | Optional labels for filtering or routing |
| `message_id` | str | auto | UUID, auto-generated |

| Method | Returns | Description |
|---|---|---|
| `to_api_dict()` | `dict` | `{"role": ..., "content": ...}` only — strips metadata for LLM API calls |
| `to_dict()` | `dict` | Full serialisation including all fields |
| `from_dict(data)` | `Message` | Reconstruct from a saved dict |
| `with_tag(tag)` | `Message` | Returns a deep copy with the tag added |

**Class `Node` (dataclass)**

One connection point on a block — either an input or an output.

| Field | Type | Default | Description |
|---|---|---|---|
| `label` | str | required | Human-readable name shown in the UI |
| `kind` | str | required | `"input"` or `"output"` — validated on creation |
| `multi` | bool | `False` | If True, accepts more than one pipe connection |
| `node_id` | str | auto | UUID, auto-generated |

| Method | Returns | Description |
|---|---|---|
| `to_dict()` | `dict` | Serialise to JSON-safe dict |
| `from_dict(data)` | `Node` | Reconstruct from a saved dict |

**Module-level helpers**

| Function | Description |
|---|---|
| `make_message(role, content, source_block)` | Convenience constructor for Message |
| `make_node(label, kind, multi)` | Convenience constructor for Node |
| `messages_to_api(messages)` | Convert list of Messages to LLM API format |
| `messages_to_dicts(messages)` | Serialise a message list to JSON-safe dicts |
| `messages_from_dicts(data)` | Deserialise a list of dicts to Message objects |

---

### harness_core/block_registry.py

A global registry mapping block type strings to their Python classes. The single place to touch when adding a new block type.

| Function | Description |
|---|---|
| `register(cls)` | Register a block class by its `BLOCK_TYPE` string |
| `get(block_type)` | Return the class for a given type string. Raises `KeyError` if unknown |
| `all_types()` | Return a sorted list of all registered type strings |
| `instantiate(block_type, **kwargs)` | Create a new block instance of the given type |

Registered at import time: `agent`, `combine`, `splitter`, `user_input`.

---

### harness_core/pipeline.py

**Class `Pipeline`**

A named directed graph of blocks connected by pipes. Has no execution logic — that lives entirely in runner.py. Serves as the shared data container passed between the UI, runner, and persistence layer.

| Attribute | Type | Description |
|---|---|---|
| `pipeline_id` | str | UUID, auto-generated |
| `name` | str | Human-readable label shown in the window title |
| `blocks` | `dict[str, BaseBlock]` | Maps block_id to block object |
| `pipes` | `dict[str, ConnectorPipe]` | Maps pipe_id to pipe object |

| Method | Description |
|---|---|
| `add_block(block)` | Insert a block into the blocks dict |
| `remove_block(block_id)` | Remove the block and all pipes connected to it |
| `add_pipe(pipe)` | Add a ConnectorPipe |
| `remove_pipe(pipe_id)` | Remove a single pipe |
| `pipes_into(block_id)` | Return all pipes whose target is the given block |
| `pipes_from(block_id)` | Return all pipes whose source is the given block |
| `to_dict()` | Full serialisation |
| `from_dict(data)` | Reconstruct using block_registry to restore correct subclasses |

---

### harness_core/graph.py

Pure functions that reason about a pipeline's graph structure. No execution logic, no I/O, no side effects. All imported by the runner before execution begins.

**Exceptions**

`CycleError` — raised when a pipeline contains a cycle (A feeds B feeds back to A).

**Functions**

| Function | Returns | Description |
|---|---|---|
| `topological_sort(pipeline)` | `list[str]` | Block IDs in valid execution order (Kahn's algorithm). Raises `CycleError` if the graph loops |
| `find_start_blocks(pipeline)` | `list[str]` | Block IDs with no incoming pipes — natural entry points |
| `find_end_blocks(pipeline)` | `list[str]` | Block IDs with no outgoing pipes — terminal blocks |
| `validate_pipeline(pipeline)` | `list[str]` | Human-readable error strings. Empty list = valid |
| `execution_layers(pipeline)` | `list[list[str]]` | Groups blocks into parallel layers by dependency order |
| `auto_layout(pipeline)` | `dict[str, tuple[float, float]]` | Calculates (x, y) positions for blocks that have no saved position. Arranges them in execution-order columns. Only returns blocks that need positioning |

---

### harness_core/runner.py

**Class `RunnerError`**

Raised when the runner refuses to start due to structural pipeline problems.

**Class `PipelineRunner`**

Executes a Pipeline block by block in topological order.

**Constructor parameters:**

| Parameter | Default | Description |
|---|---|---|
| `pipeline` | required | The Pipeline to execute |
| `max_retries` | `3` | Times to retry a failing block before giving up |
| `retry_delay` | `1.0` | Seconds between retry attempts |
| `stop_on_failure` | `True` | Abort and skip all downstream blocks on any failure |
| `on_status` | `None` | Callback `fn(block_id, status, error)` fired on every status change |
| `task_manager` | `None` | TaskManager instance; auto-created if not provided |
| `stop_event` | `None` | `threading.Event` checked between blocks for a clean stop |
| `resume` | `False` | If True, blocks already marked "done" in task_manager are skipped |

**Execution flow inside `run()`:**
1. Calls `validate_pipeline` — raises `RunnerError` on structural problems
2. Calls `topological_sort` to get execution order
3. Calls `task_manager.init_blocks()` to set up persistence (skipped on resume)
4. Clears all pipe message buffers from any previous run
5. For each block: checks stop_event, checks upstream failures, gathers inputs, calls `block.run()`, retries on exception, distributes outputs to outgoing pipes
6. On full success: deletes the task file

**Status values:** `"pending"` → `"running"` → `"done"` / `"failed"` / `"skipped"`

| Method | Returns | Description |
|---|---|---|
| `run()` | `bool` | Execute pipeline. Returns True if all blocks reached "done" |
| `get_status(block_id)` | `str` | Current status of one block |
| `get_error(block_id)` | `str \| None` | Error message for a failed block |
| `results()` | `dict[str, list[Message]]` | Final output from all terminal blocks |

---

### harness_core/run_thread.py

**Class `RunThread(QThread)`**

Runs `PipelineRunner.run()` in a background thread so the UI never freezes.

**Qt Signals:**

| Signal | Arguments | Fired when |
|---|---|---|
| `status_changed` | `block_id: str, status: str, error: str` | Any block changes state |
| `run_finished` | `success: bool` | `runner.run()` returns |
| `run_error` | `message: str` | `RunnerError` or unexpected exception |

The `on_status` callback is wired internally so MainWindow only connects signals — it never calls runner methods from the main thread.

---

### harness_core/task_manager.py

**Class `TaskManager`**

Persists pipeline execution state to `harness_data/tasks/<pipeline_id>.task.json`. Every mutating method saves to disk immediately so state survives crashes.

| Method | Description |
|---|---|
| `init_blocks(block_ids)` | Set all blocks to "pending". Preserves existing "done" entries for resume |
| `set_status(block_id, status, error)` | Update one block's status. Saves immediately |
| `increment_retry(block_id)` | Bump retry counter. Returns new count. Saves immediately |
| `get_status(block_id)` | Return saved status string, or None |
| `get_retry_count(block_id)` | Return saved retry count |
| `get_error(block_id)` | Return saved error string, or None |
| `is_complete()` | True if every block is "done" or "skipped" |
| `is_incomplete()` | True if any block is "pending", "running", or "failed" |
| `completed_block_ids()` | List of block IDs that reached "done" |
| `summary()` | Dict of status → count, e.g. `{"done": 3, "failed": 1}` |
| `save()` | Write full state to disk |
| `load(pipeline_id, tasks_dir)` *(classmethod)* | Load from disk. Returns None if no file exists |
| `has_incomplete_task(pipeline_id, tasks_dir)` *(classmethod)* | True if file exists and has unfinished blocks |
| `clear(pipeline_id, tasks_dir)` *(classmethod)* | Delete the task file after a successful run |

---

### harness_core/commands.py

Undo/redo command pattern. Every canvas mutation is wrapped in a Command object and pushed to the CommandStack.

**Class `Command` (abstract base)**

| Method | Description |
|---|---|
| `execute()` | Apply the change. Called by `CommandStack.push()` |
| `undo()` | Reverse the change exactly |
| `redo()` | Re-apply after undo (default: calls `execute()`) |

**Concrete command classes:**

| Class | execute() | undo() |
|---|---|---|
| `AddBlockCommand(scene, block)` | `scene.add_block(block)` | `scene.remove_block(block_id)` |
| `RemoveBlockCommand(scene, block_id)` | `scene.remove_block(block_id)` | Restores block + all connected pipes from snapshot |
| `AddPipeCommand(scene, pipe)` | `scene.add_pipe(pipe)` | `scene.remove_pipe(pipe_id)` |
| `RemovePipeCommand(scene, pipe_id)` | `scene.remove_pipe(pipe_id)` | Restores pipe from snapshot |
| `DuplicateBlockCommand(scene, block_id, offset)` | Clone block via to_dict/from_dict, new UUIDs, offset position | `scene.remove_block(new_block_id)` |

**Class `CommandStack`**

| Method | Returns | Description |
|---|---|---|
| `push(cmd)` | — | Execute command and add to undo history. Clears redo stack |
| `undo()` | `bool` | Undo last command. Returns False if nothing to undo |
| `redo()` | `bool` | Redo last undone command. Returns False if nothing to redo |
| `can_undo()` | `bool` | True if undo history is non-empty |
| `can_redo()` | `bool` | True if redo history is non-empty |
| `clear()` | — | Clear all history (call when a new pipeline is loaded) |

---

### harness_core/blocks/base_block.py

**Class `BaseBlock` (abstract)**

Every block inherits from this. Subclasses set `BLOCK_TYPE` as a class-level string and implement three methods.

| Attribute | Type | Description |
|---|---|---|
| `block_id` | str | UUID — auto-generated or supplied |
| `name` | str | Label shown in the UI |
| `input_nodes` | `list[Node]` | Connection points where data arrives |
| `output_nodes` | `list[Node]` | Connection points where data leaves |
| `canvas_x` | float | X position on canvas in pixels. Persisted to JSON |
| `canvas_y` | float | Y position on canvas in pixels. Persisted to JSON |

| Method | Description |
|---|---|
| `run(inputs)` *(abstract)* | Execute block. `inputs` maps `node_id → list[Message]`. Must return same shape dict |
| `get_node(node_id)` | Find a Node by ID across both input and output lists |
| `input_node_ids()` | List of input node ID strings |
| `output_node_ids()` | List of output node ID strings |
| `to_dict()` | Full serialisation merging base fields with `_extra_to_dict()` |
| `from_dict(data)` *(classmethod)* | Reconstruct. Restores node lists as typed Node objects |
| `_extra_to_dict()` | Override in subclasses to add type-specific save fields |
| `_extra_from_dict(data)` | Override in subclasses to restore type-specific fields |

---

### harness_core/blocks/connector_pipe.py

**Class `ConnectorPipe`**

A directed wire from one output node to one input node. Carries a list of Message objects at runtime.

| Attribute | Description |
|---|---|
| `pipe_id` | UUID |
| `source_block_id` | Block that produces data |
| `source_node_id` | Specific output node on the source block |
| `target_block_id` | Block that receives data |
| `target_node_id` | Specific input node on the target block |
| `messages` | Runtime message buffer. Cleared before each run. Not persisted |

`clear()` — resets the message buffer. Called by the runner before each pipeline run.

---

### harness_core/blocks/user_input_block.py

**`BLOCK_TYPE = "user_input"`**

The typical starting block of a pipeline. Holds a text string set by the user and emits it as a single `Message(role="user")` when run.

| Attribute | Description |
|---|---|
| `user_text` | Text to inject. Set via the block editor panel or test code |
| Input nodes | One: `"trigger"` (optional — can be left unconnected) |
| Output nodes | One: `"text out"` |

`run(inputs)` — creates one Message from `user_text` and returns it on `"text out"`.

---

### harness_core/blocks/agent_block.py

**`BLOCK_TYPE = "agent"`**

Sends the incoming message list to an LM Studio endpoint and appends the assistant's reply.

| Attribute | Default | Description |
|---|---|---|
| `endpoint_url` | `"http://localhost:1234/v1"` | LM Studio server address |
| `model_name` | `"local-model"` | Model string (LM Studio accepts any value) |
| `system_prompt` | `"You are a helpful assistant."` | Injected as the first system message |
| `context_policy` | `"all"` | `"all"` sends full history; `"last_n"` trims to recent messages |
| `context_n` | `10` | Number of messages kept when policy is `"last_n"` |
| Input nodes | One: `"messages in"` |
| Output nodes | One: `"messages out"` |

`_apply_context_policy(messages)` — returns trimmed message list per policy setting.

`run(inputs)` — builds API payload, calls the endpoint, wraps reply as a Message, returns original messages plus the new reply.

---

### harness_core/blocks/splitter_block.py

**`BLOCK_TYPE = "splitter"`**

Copies the incoming message list to all output nodes. Each branch gets a deep copy so mutations in one branch cannot affect others.

| Input nodes | One: `"in"` |
| Output nodes | N: `"out 1"`, `"out 2"`, … (configurable) |

| Method | Description |
|---|---|
| `add_output()` | Add a new output node. Returns the new Node |
| `remove_output(node_id)` | Remove an output node by ID. Returns True if found |

---

### harness_core/blocks/combine_block.py

**`BLOCK_TYPE = "combine"`**

Merges messages from all input nodes into one output list, preserving node order.

| Input nodes | N: `"in 1"`, `"in 2"`, … (configurable) |
| Output nodes | One: `"combined out"` |

| Method | Description |
|---|---|
| `add_input()` | Add a new input node. Returns the new Node |
| `remove_input(node_id)` | Remove an input node by ID. Returns True if found |

---

## 6. Package: harness_data

### harness_data/settings.py

**Class `Settings`**

Wraps `harness_data/settings.json`. Created once in MainWindow at startup and passed to any component that needs a configurable value.

**Factory defaults:**

| Key | Default | Type |
|---|---|---|
| `endpoint_url` | `"http://localhost:1234/v1"` | str |
| `model_name` | `"local-model"` | str |
| `max_retries` | `3` | int |
| `retry_delay` | `1.0` | float |
| `stop_on_failure` | `True` | bool |
| `theme` | `"dark"` | str |

| Method | Description |
|---|---|
| `load(path)` *(classmethod)* | Load from disk. Falls back to defaults if missing or corrupt. Merges new default keys with existing user values |
| `get(key, default)` | Read a value. Falls back through: data → DEFAULTS → supplied default |
| `set(key, value)` | Write one setting and save immediately |
| `set_many(updates)` | Write multiple settings in one save round-trip |
| `all()` | Return a shallow copy of all current settings |
| `reset_to_defaults()` | Overwrite all settings with factory defaults and save |
| `save()` | Write to disk |

Convenience properties (typed): `endpoint_url`, `model_name`, `max_retries`, `retry_delay`, `stop_on_failure`, `theme`.

---

### harness_data/pipeline_store.py

Module-level functions — no class. Manages `harness_data/pipelines/` and the index file.

| Function | Returns | Description |
|---|---|---|
| `save(pipeline)` | `str` | Write pipeline JSON to disk. Update index. Returns file path |
| `load(pipeline_id)` | `Pipeline` | Load pipeline from disk. Raises `FileNotFoundError` if missing |
| `delete(pipeline_id)` | — | Remove pipeline file and its index entry |
| `list_pipelines()` | `list[dict]` | Return `[{"pipeline_id": ..., "name": ...}]` from the index |
| `exists(pipeline_id)` | `bool` | True if a file exists for this ID |

---

## 7. Package: harness_ui

### harness_ui/main_window.py

**Class `MainWindow(QMainWindow)`**

The top-level window. Owns every major component and wires them together. Creates the command stack, canvas, and both dock panels. Manages the full run lifecycle.

**Toolbar actions:**

| Action | Shortcut | Description |
|---|---|---|
| New | Ctrl+N | Prompt for name, create empty pipeline, clear canvas and command stack |
| Save | Ctrl+S | Sync canvas positions then call `pipeline_store.save()` |
| Load | Ctrl+O | Show list of saved pipelines, load selected, redraw canvas |
| Rename | — | Edit the current pipeline name |
| Undo | Ctrl+Z | Call `command_stack.undo()` |
| Redo | Ctrl+Shift+Z | Call `command_stack.redo()` |
| Settings… | — | Open `SettingsDialog` |

**Run flow methods:**

| Method | Description |
|---|---|
| `_on_run_requested()` | Validate pipeline, build runner + thread, connect signals, start thread |
| `_on_stop_requested()` | Set stop_event; runner finishes current block then halts |
| `_on_resume_requested()` | Load existing task state from disk, build runner with `resume=True`, start thread |
| `_start_run(resume)` | Common setup for both run and resume: sync positions, build TaskManager, PipelineRunner, RunThread |
| `_on_block_status_changed(block_id, status, error)` | Slot for `RunThread.status_changed`. Updates task panel and canvas tint |
| `_on_run_finished(success)` | Slot for `RunThread.run_finished`. Updates buttons, status bar, resume button |
| `_on_run_error(message)` | Slot for `RunThread.run_error`. Shows error dialog, resets UI |
| `_check_resume_available()` | Calls `TaskManager.has_incomplete_task()` and shows/hides the Resume button |

---

### harness_ui/canvas/canvas_scene.py

**Class `CanvasScene(QGraphicsScene)`**

Owns all `BlockItem`, `NodeItem`, and `PipeItem` objects. Acts as the bridge between the visual layer and the core Pipeline.

**Raw mutation methods** (used by commands internally):

| Method | Description |
|---|---|
| `add_block(block)` | Add block to pipeline and create its visual item |
| `remove_block(block_id)` | Remove block and all connected pipes from scene and pipeline |
| `add_pipe(pipe)` | Add pipe to pipeline and create its visual item |
| `remove_pipe(pipe_id)` | Remove pipe from scene and pipeline |

**Undoable mutation methods** (go through CommandStack):

| Method | Description |
|---|---|
| `add_block_undoable(block)` | Wraps `add_block` in `AddBlockCommand` |
| `remove_block_undoable(block_id)` | Wraps in `RemoveBlockCommand` |
| `add_pipe_undoable(pipe)` | Wraps in `AddPipeCommand` |
| `remove_pipe_undoable(pipe_id)` | Wraps in `RemovePipeCommand` |
| `duplicate_block(block_id)` | Clone block via `DuplicateBlockCommand`, offset position |

**Pipe drawing state machine:**

| Method | Description |
|---|---|
| `begin_pipe_draw(source_node)` | Enter drawing mode, create ghost pipe |
| `update_pipe_draw(scene_pos)` | Move ghost pipe endpoint, highlight compatible nodes near cursor |
| `finish_pipe_draw(target_node)` | Validate, create ConnectorPipe, replace ghost with real pipe |
| `cancel_pipe_draw()` | Discard ghost, exit drawing mode, reset node highlights |

**Other methods:**

| Method | Description |
|---|---|
| `on_block_moved(block_id)` | Called by BlockItem when dragged. Redraws all connected pipe curves |
| `delete_selected()` | Remove all selected blocks and pipes (undoable) |
| `selectAll()` | Select all items in the scene |
| `load_pipeline(pipeline)` | Clear scene, apply auto_layout, rebuild all visual items |
| `sync_positions()` | Write each BlockItem's scene pos back to `block.canvas_x/y` |
| `set_block_status(block_id, status)` | Update one block's visual tint |
| `reset_block_statuses()` | Reset all blocks to "pending" tint before a new run |

---

### harness_ui/canvas/canvas_view.py

**Class `CanvasView(QGraphicsView)`**

Scrollable, zoomable viewport wrapping the canvas scene.

| Control | Action |
|---|---|
| Middle mouse drag / Space+drag | Pan the canvas |
| Mouse wheel | Zoom in/out (range: 25%–400%) |
| Ctrl+A | Select all items |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z | Redo |
| Ctrl+D | Duplicate selected block |
| Delete | Remove selected blocks and pipes |
| Escape | Cancel pipe drawing |

| Method | Description |
|---|---|
| `zoom_in()` | Multiply zoom by ZOOM_STEP (1.15) |
| `zoom_out()` | Divide zoom by ZOOM_STEP |
| `reset_zoom()` | Return to 100% |

---

### harness_ui/canvas/block_item.py

**Class `BlockItem(QGraphicsItem)`**

Draggable visual rectangle for one block. Owns child NodeItems.

**Block type accent colours:**

| Block type | Colour |
|---|---|
| `user_input` | Purple `#9b59b6` |
| `agent` | Blue `#2980b9` |
| `splitter` | Orange `#e67e22` |
| `combine` | Green `#27ae60` |

**Execution status body tints:**

| Status | Colour |
|---|---|
| running | Amber `#f39c12` |
| done | Green `#27ae60` |
| failed | Red `#c0392b` |
| skipped | Grey `#555555` |

| Method | Description |
|---|---|
| `set_status(status)` | Update body tint to reflect execution state |
| `node_items()` | Return all child NodeItems |
| `get_node_item(node_id)` | Find a child NodeItem by node_id |
| `rebuild_nodes()` | Re-create NodeItems after node count changes (splitter/combine) |
| `update_node_positions()` | Reposition existing NodeItems after a resize |

When dragged, `itemChange` notifies the scene to redraw connected pipe curves. On mouse release, the block's final position is written back to `block.canvas_x/y`.

---

### harness_ui/canvas/node_item.py

**Class `NodeItem(QGraphicsEllipseItem)`**

Small 12px circle on the edge of a BlockItem.

| Visual state | Appearance | When |
|---|---|---|
| `default` | Dark grey fill | Normal |
| `hover` | White fill | Mouse over |
| `valid` | Green fill | Valid pipe target during drawing |
| `invalid` | Red fill | Incompatible node during drawing |

| Method | Description |
|---|---|
| `center_scene_pos()` | Returns the node's centre in scene coordinates |
| `set_draw_state(state)` | Set visual state: `"default"`, `"hover"`, `"valid"`, `"invalid"` |

Input nodes sit on the left edge of their parent block; output nodes sit on the right edge.

---

### harness_ui/canvas/pipe_item.py

**Class `PipeItem(QGraphicsPathItem)`**

Cubic Bézier curve connecting a source NodeItem to a target NodeItem.

| Visual state | Appearance |
|---|---|
| Normal | Solid light-grey line |
| Selected | Bright white line |
| Ghost | Dashed semi-transparent (while being drawn) |

| Method | Description |
|---|---|
| `update_path()` | Recalculate and redraw the Bézier curve from current node positions |
| `set_ghost_target(pos)` | Move the free end of a ghost pipe to follow the mouse |
| `set_target_node(node_item)` | Finalise the pipe by attaching it to a real target node |
| `set_ghost(is_ghost)` | Switch between ghost and real appearance |

The control points for the Bézier curve extend 80px horizontally from each endpoint, creating a smooth S-curve even when blocks are far apart.

---

### harness_ui/panels/block_sidebar.py

**Class `BlockSidebar(QWidget)`**

Left-dock panel shown when no block is selected. One styled button per registered block type. Clicking a button calls the MainWindow callback which creates the block and adds it to the canvas centred in the current viewport.

`refresh()` — rebuilds the button list from `block_registry.all_types()`. Call if new block types are registered at runtime.

---

### harness_ui/panels/block_editor.py

**Class `BlockEditorPanel(QWidget)`**

Left-dock panel shown when a block is selected on the canvas. Dynamically generates the appropriate form fields for the selected block type. All field changes write directly to the core block object — no Apply button.

| Block type | Fields shown |
|---|---|
| All types | Name |
| `agent` | Endpoint URL, Model name, System prompt (multi-line), Context policy (dropdown), Context N (spin box — enabled only when policy is "last_n") |
| `user_input` | User text (multi-line area) |
| `splitter` | Output node count with + / − buttons |
| `combine` | Input node count with + / − buttons |

| Method | Description |
|---|---|
| `load_block(block, scene)` | Populate form from block object |
| `clear()` | Reset to empty placeholder state |

---

### harness_ui/panels/task_panel.py

**Class `TaskPanel(QWidget)`**

Right-dock panel with execution status and run controls.

**Status list:** one row per block showing a coloured symbol and the block name.

| Symbol | Colour | Status |
|---|---|---|
| · | Grey | pending |
| ▶ | Amber | running |
| ✓ | Green | done |
| ✗ | Red | failed |
| ⊘ | Dark grey | skipped |

**Button state machine:**

| App state | Run/Stop button | Resume button |
|---|---|---|
| Idle | "▶ Run Pipeline" (green) | Hidden (or shown if incomplete task exists) |
| Running | "■ Stop" (red) | Hidden |
| Finished | "▶ Run Pipeline" (green) | Hidden (or shown on partial failure) |

| Method | Description |
|---|---|
| `init_blocks(blocks)` | Populate status list. `blocks` is `dict[block_id → name]` in execution order |
| `update_block_status(block_id, status, error)` | Update one row's symbol and colour. Show error label if error is non-empty |
| `on_run_started()` | Switch Run→Stop, hide resume button, clear error labels |
| `on_run_finished(success, summary)` | Switch Stop→Run, show completion summary line |
| `show_resume_button(show)` | Show or hide the Resume button |

---

### harness_ui/panels/settings_dialog.py

**Class `SettingsDialog(QDialog)`**

Modal settings form. Opened from the toolbar Settings… button.

| Field | Widget | Setting key |
|---|---|---|
| Endpoint URL | QLineEdit | `endpoint_url` |
| Model Name | QLineEdit | `model_name` |
| Max Retries | QSpinBox (0–20) | `max_retries` |
| Retry Delay | QDoubleSpinBox (0–60s) | `retry_delay` |
| Stop on Failure | QCheckBox | `stop_on_failure` |

**Buttons:** OK (saves and closes), Cancel (discards all changes), Reset to Defaults (restores factory values and repopulates the form without closing).

---

## 8. Test Files

All tests live in `tests/` and are run with `python -m pytest` from the project root.

| File | Count | What it tests |
|---|---|---|
| `test_message.py` | 18 | Message validation, roles, serialisation, tags, Node dataclass |
| `test_blocks.py` | 22 | UserInput/Splitter/Combine/Agent run logic, dynamic node management, serialisation |
| `test_pipeline.py` | 11 | Pipeline add/remove block/pipe, graph queries, pipeline_store save/load/delete/list |
| `test_graph.py` | 16 | Topological sort, cycle detection, start/end blocks, execution layers |
| `test_runner.py` | 13 | Execution order, message flow, retries, failure propagation, splitter+combine |
| `test_task_manager.py` | 17 | State management, completeness checks, persistence, resume-safe init |
| `test_settings.py` | 16 | Load, merge with defaults, corruption recovery, set/set_many, reset, properties |
| `test_phase5_core.py` | 28 | auto_layout column placement, stop_event, resume, CommandStack all command types |

**Manual test scripts** (not collected by pytest):

`test_lm_studio.py` — run with `python test_lm_studio.py "your message"`. Steps through 6 labelled checks ending with a live LM Studio call. Requires LM Studio running with a model loaded.

`test_integration.py` — run with `python test_integration.py`. 70-check automated test covering the complete backend lifecycle with fake blocks. No LLM call required.

---

## 9. Data Formats

### Pipeline JSON (`harness_data/pipelines/<pipeline_id>.json`)

```json
{
  "pipeline_id": "uuid-string",
  "name": "My Pipeline",
  "blocks": [
    {
      "block_id": "uuid-string",
      "block_type": "user_input",
      "name": "User Input",
      "canvas_x": 80.0,
      "canvas_y": 80.0,
      "input_nodes": [
        {"node_id": "uuid", "label": "trigger", "kind": "input", "multi": false}
      ],
      "output_nodes": [
        {"node_id": "uuid", "label": "text out", "kind": "output", "multi": false}
      ],
      "user_text": "Hello, agent!"
    }
  ],
  "pipes": [
    {
      "pipe_id": "uuid-string",
      "source_block_id": "uuid",
      "source_node_id": "uuid",
      "target_block_id": "uuid",
      "target_node_id": "uuid"
    }
  ]
}
```

### Message envelope (in-memory, not persisted)

```json
{
  "message_id": "uuid-string",
  "role": "user",
  "content": "Hello, agent!",
  "source_block": "block-uuid",
  "timestamp": "2024-01-01T12:00:00+00:00",
  "tags": []
}
```

### Task file (`harness_data/tasks/<pipeline_id>.task.json`)

```json
{
  "pipeline_id": "uuid-string",
  "pipeline_name": "My Pipeline",
  "started_at": "2024-01-01T12:00:00+00:00",
  "updated_at": "2024-01-01T12:01:30+00:00",
  "block_states": {
    "block-uuid-1": {"status": "done",    "retry_count": 0, "error": null},
    "block-uuid-2": {"status": "running", "retry_count": 1, "error": null},
    "block-uuid-3": {"status": "pending", "retry_count": 0, "error": null}
  }
}
```

### Settings file (`harness_data/settings.json`)

```json
{
  "endpoint_url": "http://localhost:1234/v1",
  "model_name": "local-model",
  "max_retries": 3,
  "retry_delay": 1.0,
  "stop_on_failure": true,
  "theme": "dark"
}
```

---

## 10. How to Extend the System

### Adding a new block type

1. Create `harness_core/blocks/my_block.py`. Subclass `BaseBlock`:

```python
from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node, make_message

class MyBlock(BaseBlock):
    BLOCK_TYPE = "my_block"   # unique string — no spaces

    def __init__(self, name="My Block", block_id=None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("in",  "input")]
        self.output_nodes = [make_node("out", "output")]
        # Add any config attributes here
        self.my_setting = "default"

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        msgs = inputs.get(self.input_nodes[0].node_id, [])
        reply = make_message("assistant", "processed", self.block_id)
        return {self.output_nodes[0].node_id: msgs + [reply]}

    def _extra_to_dict(self) -> dict:
        return {"my_setting": self.my_setting}

    def _extra_from_dict(self, data: dict) -> None:
        self.my_setting = data.get("my_setting", "default")
```

2. Register it in `harness_core/block_registry.py`:

```python
from harness_core.blocks.my_block import MyBlock
register(MyBlock)
```

That's all. The block will appear in the UI sidebar, be loadable from saved pipelines, and be available to the runner.

### Adding block editor fields for the new type

In `harness_ui/panels/block_editor.py`, add an `elif` branch in `_rebuild()`:

```python
elif b.BLOCK_TYPE == "my_block":
    self._my_block_fields(b, form)
```

Then implement `_my_block_fields(self, b, form)` using the same widget pattern as the existing agent/user_input methods.

### Adding an icon/colour for the new block type

In `harness_ui/canvas/block_item.py`, add an entry to the `ACCENT` dict:

```python
ACCENT = {
    "user_input": "#9b59b6",
    "agent":      "#2980b9",
    "splitter":   "#e67e22",
    "combine":    "#27ae60",
    "my_block":   "#16a085",   # teal
}
```

Also add metadata to `harness_ui/panels/block_sidebar.py` in the `BLOCK_META` dict for the sidebar button label and description.

---

## 11. Development History

The project was built in five phases, each verifiable and independently testable before the next began.

| Phase | What was built | Tests added |
|---|---|---|
| 0 | Folder structure, all placeholder files, `main.py` entry point, PyQt6 shell window | None yet |
| 1 | `Message` and `Node` dataclasses, all five block types with typed models, `Pipeline`, `pipeline_store`, project files (`pyproject.toml`, `README.md`, `CHANGELOG.md`, `.gitignore`) | 49 |
| 2 | `graph.py` (topological sort, cycle detection, validation, layers), `runner.py` (full execution with retries), `task_manager.py` (full persistence + resume logic) | +48 = 97 |
| 3 | `settings.py` (Settings class + JSON persistence), `test_integration.py` (70-check full lifecycle test), bug fix: runner `TaskManager.clear()` now passes `tasks_dir` | +16 = 113 |
| 4 | Canvas: `block_item.py`, `node_item.py`, `pipe_item.py`, `canvas_scene.py`, `canvas_view.py`. Panels: `block_sidebar.py`, `block_editor.py`, `task_panel.py` (Phase 4 version). Toolbar with New/Save/Load. Dark theme | 0 (UI not unit-testable without display) |
| 5 | `run_thread.py`, `commands.py` (undo/redo), `settings_dialog.py`, `auto_layout()` in graph.py, full `task_panel.py` with Run/Stop/Resume wiring, complete `main_window.py` run flow, Ctrl+Z/D/Shift+Z shortcuts, stop_event and resume in runner | +28 = 141 |

Package rename from `ui/core/data` to `harness_ui/harness_core/harness_data` was done to avoid collision with globally-installed Python packages that use the same generic names.

---

## 12. Running the Project

### Requirements

```
Python 3.11 or newer
PyQt6 >= 6.6.0
openai >= 1.0.0
LM Studio (https://lmstudio.ai/) with a model loaded and local server started
```

### Install dependencies

```bash
pip install PyQt6 openai
```

### Start LM Studio

Open LM Studio, load any model, and start the local server on port 1234 (the default).

### Run the application

```bash
cd agent_harness
python main.py
```

### Run the test suite

```bash
cd agent_harness
python -m pytest                            # all 141 tests
python -m pytest tests/test_phase5_core.py  # specific file
python -m pytest -v                         # verbose output
```

### Run the LM Studio smoke test

```bash
python test_lm_studio.py "What is the capital of France?"
```

### Run the backend integration test (no LLM needed)

```bash
python test_integration.py
```

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| Ctrl+N | New pipeline |
| Ctrl+S | Save pipeline |
| Ctrl+O | Load pipeline |
| Ctrl+Z | Undo |
| Ctrl+Shift+Z | Redo |
| Ctrl+D | Duplicate selected block |
| Ctrl+A | Select all |
| Delete | Remove selected items |
| Middle mouse / Space+drag | Pan canvas |
| Mouse wheel | Zoom in/out |
| Escape | Cancel pipe drawing |
