"""
core/graph.py — Graph analysis utilities for pipelines.

This module contains pure functions that reason about a pipeline's
graph structure. No execution logic lives here — the runner imports
these to decide what order to run blocks in and to detect problems
before execution starts.

The key algorithm is a topological sort (Kahn's algorithm), which
produces a valid execution order: every block runs only after all
blocks that feed into it have already completed.

Cycle detection
---------------
A cycle means block A feeds into block B which eventually feeds back
into block A — making it impossible to decide who runs first. This is
an invalid pipeline configuration and the runner will refuse to run it.
"""

from __future__ import annotations
from collections import deque
from harness_core.pipeline import Pipeline
from harness_core.blocks.base_block import BaseBlock


class CycleError(Exception):
    """Raised when a pipeline's graph contains a cycle."""


class DisconnectedInputError(Exception):
    """Raised when a non-optional input node has no incoming pipe."""


def topological_sort(pipeline: Pipeline) -> list[str]:
    """
    Return block_ids in a valid execution order using Kahn's algorithm.

    Raises CycleError if the graph contains a cycle.

    How Kahn's algorithm works
    --------------------------
    1. Count how many incoming pipes each block has (its "in-degree").
    2. All blocks with in-degree 0 (no dependencies) go into a ready queue.
    3. Pick one from the queue, add it to the result, then reduce the
       in-degree of every block it feeds into. If any of those drop to 0,
       add them to the queue.
    4. Repeat until the queue is empty.
    5. If the result doesn't contain every block, a cycle exists.
    """
    blocks = pipeline.blocks
    pipes = list(pipeline.pipes.values())

    # Build a map: block_id -> set of block_ids that must run before it
    in_degree: dict[str, int] = {bid: 0 for bid in blocks}
    # downstream[bid] = list of block_ids that this block feeds into
    downstream: dict[str, list[str]] = {bid: [] for bid in blocks}

    for pipe in pipes:
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src not in blocks or tgt not in blocks:
            continue   # dangling pipe — skip gracefully
        in_degree[tgt] += 1
        downstream[src].append(tgt)

    # Seed queue with all blocks that have no upstream dependencies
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
        # Some blocks were never added — they're part of a cycle
        in_cycle = [bid for bid in blocks if bid not in order]
        names = [blocks[bid].name for bid in in_cycle]
        raise CycleError(
            f"Pipeline contains a cycle involving blocks: {names}"
        )

    return order


def find_start_blocks(pipeline: Pipeline) -> list[str]:
    """
    Return block_ids of blocks that have no incoming pipes.
    These are the natural starting points of a pipeline.
    """
    blocks_with_inputs = {p.target_block_id for p in pipeline.pipes.values()}
    return [bid for bid in pipeline.blocks if bid not in blocks_with_inputs]


def find_end_blocks(pipeline: Pipeline) -> list[str]:
    """
    Return block_ids of blocks that have no outgoing pipes.
    These are the terminal blocks — their output is the pipeline's final result.
    """
    blocks_with_outputs = {p.source_block_id for p in pipeline.pipes.values()}
    return [bid for bid in pipeline.blocks if bid not in blocks_with_outputs]


def validate_pipeline(pipeline: Pipeline) -> list[str]:
    """
    Run all structural checks on a pipeline. Returns a list of
    human-readable warning/error strings. An empty list means the
    pipeline looks valid.

    Checks performed:
    - Pipeline has at least one block
    - No cycles exist
    - At least one start block exists
    """
    errors: list[str] = []

    if not pipeline.blocks:
        errors.append("Pipeline has no blocks.")
        return errors   # no point checking further

    try:
        topological_sort(pipeline)
    except CycleError as e:
        errors.append(str(e))

    starts = find_start_blocks(pipeline)
    if not starts:
        errors.append("Pipeline has no start blocks (every block has an incoming pipe — cycle?).")

    return errors


def execution_layers(pipeline: Pipeline) -> list[list[str]]:
    """
    Group blocks into layers where all blocks in a layer can potentially
    run in parallel (all their dependencies are in earlier layers).

    Returns a list of lists of block_ids.
    This is used by the runner to understand parallelism opportunities,
    even if the Phase 2 runner executes them sequentially for simplicity.
    """
    blocks = pipeline.blocks
    pipes = list(pipeline.pipes.values())

    in_degree: dict[str, int] = {bid: 0 for bid in blocks}
    downstream: dict[str, list[str]] = {bid: [] for bid in blocks}

    for pipe in pipes:
        src = pipe.source_block_id
        tgt = pipe.target_block_id
        if src not in blocks or tgt not in blocks:
            continue
        in_degree[tgt] += 1
        downstream[src].append(tgt)

    layers: list[list[str]] = []
    remaining = set(blocks.keys())

    while remaining:
        # All blocks in `remaining` with in_degree 0 form the next layer
        layer = [bid for bid in remaining if in_degree[bid] == 0]
        if not layer:
            break   # cycle — stop (validate_pipeline catches this separately)
        layers.append(layer)
        for bid in layer:
            remaining.remove(bid)
            for child in downstream[bid]:
                in_degree[child] -= 1

    return layers


def auto_layout(pipeline: Pipeline) -> dict[str, tuple[float, float]]:
    """
    Calculate automatic (x, y) positions for blocks that have no saved
    position (canvas_x == 0 and canvas_y == 0).

    Blocks are arranged in columns by execution layer so the visual
    graph flows left-to-right, matching the data-flow direction.

    Returns a dict mapping block_id -> (x, y).
    Only blocks that need positioning are included — blocks that
    already have a non-zero position are omitted so saved layouts
    are never overwritten.

    Layout parameters
    -----------------
    COL_WIDTH   : horizontal gap between columns (pixels)
    ROW_HEIGHT  : vertical gap between blocks in the same column
    ORIGIN_X/Y  : top-left starting position of the grid
    """
    COL_WIDTH  = 260
    ROW_HEIGHT = 130
    ORIGIN_X   = 80
    ORIGIN_Y   = 80

    # Identify blocks that need positioning
    needs_layout = {
        bid for bid, block in pipeline.blocks.items()
        if block.canvas_x == 0.0 and block.canvas_y == 0.0
    }
    if not needs_layout:
        return {}

    try:
        layers = execution_layers(pipeline)
    except Exception:
        # Cycle or empty pipeline — just stack everything vertically
        positions: dict[str, tuple[float, float]] = {}
        for i, bid in enumerate(pipeline.blocks):
            if bid in needs_layout:
                positions[bid] = (ORIGIN_X, ORIGIN_Y + i * ROW_HEIGHT)
        return positions

    positions = {}
    for col, layer in enumerate(layers):
        x = ORIGIN_X + col * COL_WIDTH
        needs_in_layer = [bid for bid in layer if bid in needs_layout]
        for row, bid in enumerate(needs_in_layer):
            y = ORIGIN_Y + row * ROW_HEIGHT
            positions[bid] = (x, y)

    return positions
