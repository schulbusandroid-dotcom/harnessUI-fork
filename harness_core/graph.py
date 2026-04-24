"""
core/graph.py — Graph analysis utilities for pipelines.

This module contains pure functions that reason about a pipeline's
graph structure. No execution logic lives here — the runner imports
these to decide what order to run blocks in and to detect problems
before execution starts.

Acyclic pipelines
-----------------
topological_sort() (Kahn's algorithm) gives a valid linear execution order
where every block runs after all blocks that feed into it.

Cyclic pipelines (loops)
------------------------
Cycles are allowed when each strongly connected component (SCC) contains
exactly one LoopControllerBlock. find_sccs() uses Tarjan's algorithm to
identify all SCCs. execution_plan() returns a mixed list where singleton
blocks are plain str IDs and loop SCCs are list[str] groups; the runner
processes them in order.

Validation
----------
validate_pipeline() accepts pipelines with loops (SCCs containing a
LoopControllerBlock) and rejects bare cycles (no controller) or multiple
controllers in one SCC.
"""

from __future__ import annotations
from collections import deque
from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock


class CycleError(Exception):
    """Raised when a pipeline's graph contains a bare cycle (no LoopControllerBlock)."""


class DisconnectedInputError(Exception):
    """Raised when a non-optional input node has no incoming pipe."""


# ---------------------------------------------------------------------------
# Acyclic helpers — unchanged behaviour
# ---------------------------------------------------------------------------

def topological_sort(pipeline: Pipeline) -> list[str]:
    """
    Return block_ids in a valid execution order using Kahn's algorithm.

    Raises CycleError if the graph contains any cycle. Use execution_plan()
    instead when the pipeline may contain LoopControllerBlock cycles.
    """
    blocks = pipeline.blocks
    pipes  = list(pipeline.pipes.values())

    in_degree:  dict[str, int]       = {bid: 0  for bid in blocks}
    downstream: dict[str, list[str]] = {bid: [] for bid in blocks}

    for pipe in pipes:
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src not in blocks or tgt not in blocks:
            continue
        in_degree[tgt] += 1
        downstream[src].append(tgt)

    queue: deque[str] = deque(
        bid for bid, deg in in_degree.items() if deg == 0
    )
    order: list[str] = []

    while queue:
        bid = queue.popleft()
        order.append(bid)
        for child in downstream[bid]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                queue.append(child)

    if len(order) != len(blocks):
        in_cycle = [bid for bid in blocks if bid not in order]
        names = [blocks[bid].name for bid in in_cycle]
        raise CycleError(
            f"Pipeline contains a cycle involving blocks: {names}"
        )

    return order


def find_start_blocks(pipeline: Pipeline) -> list[str]:
    """Return block_ids of blocks that have no incoming pipes."""
    blocks_with_inputs = {p.target_block_id for p in pipeline.pipes.values()}
    return [bid for bid in pipeline.blocks if bid not in blocks_with_inputs]


def find_end_blocks(pipeline: Pipeline) -> list[str]:
    """Return block_ids of blocks that have no outgoing pipes."""
    blocks_with_outputs = {p.source_block_id for p in pipeline.pipes.values()}
    return [bid for bid in pipeline.blocks if bid not in blocks_with_outputs]


# ---------------------------------------------------------------------------
# SCC detection — Tarjan's algorithm
# ---------------------------------------------------------------------------

def find_sccs(pipeline: Pipeline) -> list[list[str]]:
    """
    Return all strongly connected components using Tarjan's algorithm.

    Each SCC is a list of block_ids. Singleton SCCs (one block, no
    self-loop) represent ordinary non-looping blocks. SCCs of size > 1
    represent loop groups.

    SCCs are returned in reverse topological order of the condensed DAG
    (i.e. later SCCs in the pipeline come first in the list) — callers
    that need topological order should reverse or use execution_plan().
    """
    blocks     = list(pipeline.blocks.keys())
    adjacency: dict[str, list[str]] = {bid: [] for bid in blocks}

    for pipe in pipeline.pipes.values():
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src in adjacency and tgt in adjacency:
            adjacency[src].append(tgt)

    index_counter: list[int]       = [0]
    stack:         list[str]       = []
    index:         dict[str, int]  = {}
    lowlink:       dict[str, int]  = {}
    on_stack:      dict[str, bool] = {}
    sccs:          list[list[str]] = []

    def _strongconnect(v: str) -> None:
        index[v]   = index_counter[0]
        lowlink[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack[v] = True

        for w in adjacency[v]:
            if w not in index:
                _strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif on_stack[w]:
                lowlink[v] = min(lowlink[v], index[w])

        if lowlink[v] == index[v]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack[w] = False
                scc.append(w)
                if w == v:
                    break
            sccs.append(scc)

    for v in blocks:
        if v not in index:
            _strongconnect(v)

    return sccs


# ---------------------------------------------------------------------------
# Execution plan — handles both acyclic blocks and loop SCCs
# ---------------------------------------------------------------------------

def execution_plan(pipeline: Pipeline) -> list[str | list[str]]:
    """
    Return an ordered execution plan for the pipeline.

    Each element is either:
    - str        — a single block_id (normal, non-looping block)
    - list[str]  — a group of block_ids forming a loop SCC

    The list is in dependency order: items earlier in the list produce
    outputs consumed by items later in the list.

    Works correctly for both acyclic pipelines and pipelines that contain
    LoopControllerBlock cycles.
    """
    all_sccs = find_sccs(pipeline)

    # Classify SCCs: multi-block SCCs are loop groups
    loop_scc_by_repr: dict[str, list[str]] = {}
    scc_repr_of:      dict[str, str]       = {}   # block_id -> SCC representative

    for scc in all_sccs:
        if len(scc) > 1:
            repr_id = min(scc)
            loop_scc_by_repr[repr_id] = scc
            for bid in scc:
                scc_repr_of[bid] = repr_id

    # Build condensed graph: each node is either a block_id or an SCC repr
    condensed_nodes: set[str] = set()
    for bid in pipeline.blocks:
        condensed_nodes.add(scc_repr_of.get(bid, bid))

    condensed_in_degree:  dict[str, int]      = {cn: 0   for cn in condensed_nodes}
    condensed_downstream: dict[str, set[str]] = {cn: set() for cn in condensed_nodes}

    for pipe in pipeline.pipes.values():
        src_c = scc_repr_of.get(pipe.source_block_id, pipe.source_block_id)
        tgt_c = scc_repr_of.get(pipe.target_block_id, pipe.target_block_id)
        if src_c not in condensed_nodes or tgt_c not in condensed_nodes:
            continue
        if src_c == tgt_c:
            continue   # internal edge within an SCC — not a cross-edge
        if tgt_c not in condensed_downstream[src_c]:
            condensed_downstream[src_c].add(tgt_c)
            condensed_in_degree[tgt_c] += 1

    # Kahn's on the condensed graph
    queue: deque[str] = deque(
        cn for cn, deg in condensed_in_degree.items() if deg == 0
    )
    ordered_condensed: list[str] = []

    while queue:
        cn = queue.popleft()
        ordered_condensed.append(cn)
        for child in condensed_downstream[cn]:
            condensed_in_degree[child] -= 1
            if condensed_in_degree[child] == 0:
                queue.append(child)

    # Build the final plan
    plan: list[str | list[str]] = []
    for cn in ordered_condensed:
        if cn in loop_scc_by_repr:
            plan.append(loop_scc_by_repr[cn])
        else:
            plan.append(cn)

    return plan


def find_back_edge_ids(pipeline: Pipeline) -> set[str]:
    """
    Return the pipe_ids of all back-edges in the pipeline.

    A back-edge is a pipe whose source and target are both in the same
    multi-block SCC and whose target is the LoopControllerBlock of that SCC.
    These are the pipes that carry feedback from the loop body back to the
    controller at the start of the next iteration.
    """
    all_sccs = find_sccs(pipeline)
    loop_sccs = [scc for scc in all_sccs if len(scc) > 1]

    # Build a lookup: block_id -> frozenset of block_ids in its SCC
    scc_set_of: dict[str, frozenset[str]] = {}
    for scc in loop_sccs:
        fs = frozenset(scc)
        for bid in scc:
            scc_set_of[bid] = fs

    back_edges: set[str] = set()
    for pipe in pipeline.pipes.values():
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src not in scc_set_of or tgt not in scc_set_of:
            continue
        if scc_set_of[src] != scc_set_of[tgt]:
            continue
        # Both in the same loop SCC — back-edge if target is the LoopControllerBlock
        tgt_block = pipeline.blocks.get(tgt)
        if tgt_block and tgt_block.BLOCK_TYPE == "loop_controller":
            back_edges.add(pipe.pipe_id)

    return back_edges


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_pipeline(pipeline: Pipeline) -> list[str]:
    """
    Run all structural checks on a pipeline. Returns a list of human-readable
    error strings. An empty list means the pipeline is valid.

    Cycles are permitted when each SCC contains exactly one LoopControllerBlock.
    """
    errors: list[str] = []

    if not pipeline.blocks:
        errors.append("Pipeline has no blocks.")
        return errors

    # Validate every multi-block SCC (loop group)
    all_sccs = find_sccs(pipeline)
    for scc in all_sccs:
        if len(scc) <= 1:
            continue
        ctrl_blocks = [
            bid for bid in scc
            if pipeline.blocks[bid].BLOCK_TYPE == "loop_controller"
        ]
        if len(ctrl_blocks) == 0:
            names = [pipeline.blocks[bid].name for bid in scc]
            errors.append(
                f"Cycle detected in blocks {names}. "
                f"Add a Loop Controller block to the loop to manage termination."
            )
        elif len(ctrl_blocks) > 1:
            names = [pipeline.blocks[bid].name for bid in ctrl_blocks]
            errors.append(
                f"Loop has {len(ctrl_blocks)} Loop Controller blocks {names}. "
                f"Only one Loop Controller is allowed per loop."
            )

    starts = find_start_blocks(pipeline)
    if not starts:
        errors.append(
            "Pipeline has no start blocks (every block has an incoming pipe)."
        )

    return errors


# ---------------------------------------------------------------------------
# Execution layers (for parallel scheduling analysis on acyclic pipelines)
# ---------------------------------------------------------------------------

def execution_layers(pipeline: Pipeline) -> list[list[str]]:
    """
    Group blocks into layers where all blocks in a layer can potentially
    run in parallel. Returns a list of lists of block_ids.

    Only meaningful for acyclic pipelines. Stops early if a cycle is found
    (validate_pipeline catches that separately).
    """
    blocks = pipeline.blocks
    pipes  = list(pipeline.pipes.values())

    in_degree:  dict[str, int]       = {bid: 0  for bid in blocks}
    downstream: dict[str, list[str]] = {bid: [] for bid in blocks}

    for pipe in pipes:
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src not in blocks or tgt not in blocks:
            continue
        in_degree[tgt] += 1
        downstream[src].append(tgt)

    layers:    list[list[str]] = []
    remaining: set[str]        = set(blocks.keys())

    while remaining:
        layer = [bid for bid in remaining if in_degree[bid] == 0]
        if not layer:
            break   # cycle — stop
        layers.append(layer)
        for bid in layer:
            remaining.remove(bid)
            for child in downstream[bid]:
                in_degree[child] -= 1

    return layers


# ---------------------------------------------------------------------------
# Auto-layout
# ---------------------------------------------------------------------------

def auto_layout(pipeline: Pipeline) -> dict[str, tuple[float, float]]:
    """
    Calculate automatic (x, y) positions for blocks that have no saved
    position (canvas_x == 0 and canvas_y == 0).

    For acyclic pipelines, blocks are arranged in execution-layer columns.
    For cyclic pipelines, the execution_plan() order is used with each item
    (singleton or SCC group) forming its own column.

    Returns a dict mapping block_id -> (x, y). Only unpositioned blocks
    are included.
    """
    COL_WIDTH  = 260
    ROW_HEIGHT = 130
    ORIGIN_X   = 80
    ORIGIN_Y   = 80

    needs_layout = {
        bid for bid, block in pipeline.blocks.items()
        if block.canvas_x == 0.0 and block.canvas_y == 0.0
    }
    if not needs_layout:
        return {}

    positions: dict[str, tuple[float, float]] = {}

    # Try layer-based layout first (works perfectly for acyclic pipelines)
    try:
        layers = execution_layers(pipeline)
        all_in_layers = {bid for layer in layers for bid in layer}
        if len(all_in_layers) < len(pipeline.blocks):
            raise ValueError("Incomplete layers — pipeline has cycles")

        for col, layer in enumerate(layers):
            x = ORIGIN_X + col * COL_WIDTH
            row = 0
            for bid in layer:
                if bid in needs_layout:
                    positions[bid] = (x, ORIGIN_Y + row * ROW_HEIGHT)
                    row += 1
        return positions

    except Exception:
        pass

    # Cyclic pipeline: use execution_plan order; each item is one column
    try:
        plan = execution_plan(pipeline)
        for col, item in enumerate(plan):
            x        = ORIGIN_X + col * COL_WIDTH
            bid_list = [item] if isinstance(item, str) else item
            row      = 0
            for bid in bid_list:
                if bid in needs_layout:
                    positions[bid] = (x, ORIGIN_Y + row * ROW_HEIGHT)
                    row += 1
        return positions

    except Exception:
        pass

    # Last-resort fallback: stack everything vertically
    for i, bid in enumerate(pipeline.blocks):
        if bid in needs_layout:
            positions[bid] = (ORIGIN_X, ORIGIN_Y + i * ROW_HEIGHT)
    return positions
