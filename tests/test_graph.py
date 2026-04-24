"""
tests/test_graph.py — Unit tests for graph analysis utilities.
"""

import pytest
from harness_core.pipeline import Pipeline
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
from harness_core.blocks.loop_controller_block import LoopControllerBlock
from harness_core.graph import (
    topological_sort, find_start_blocks, find_end_blocks,
    validate_pipeline, execution_layers, execution_plan,
    find_sccs, find_back_edge_ids, CycleError,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def linear_pipeline(n=3) -> tuple[Pipeline, list[str]]:
    """A → B → C ... chain of UserInputBlocks (n blocks total)."""
    p = Pipeline(name="Linear")
    blocks = [UserInputBlock(name=f"Block {i}") for i in range(n)]
    for b in blocks:
        p.add_block(b)
    for i in range(n - 1):
        pipe = ConnectorPipe(
            source_block_id=blocks[i].block_id,
            source_node_id=blocks[i].output_nodes[0].node_id,
            target_block_id=blocks[i + 1].block_id,
            target_node_id=blocks[i + 1].input_nodes[0].node_id,
        )
        p.add_pipe(pipe)
    return p, [b.block_id for b in blocks]


def fan_out_pipeline() -> tuple[Pipeline, dict]:
    """UserInput → Splitter → [AgentA, AgentB] → Combine → UserInput(end)."""
    p = Pipeline(name="FanOut")
    inp = UserInputBlock(name="Input")
    spl = SplitterBlock(name="Split", num_outputs=2)
    ag1 = AgentBlock(name="AgentA")
    ag2 = AgentBlock(name="AgentB")
    cmb = CombineBlock(name="Combine", num_inputs=2)
    end = UserInputBlock(name="End")

    for b in [inp, spl, ag1, ag2, cmb, end]:
        p.add_block(b)

    def pipe(src, src_node, tgt, tgt_node):
        p.add_pipe(ConnectorPipe(src.block_id, src_node, tgt.block_id, tgt_node))

    pipe(inp, inp.output_nodes[0].node_id, spl, spl.input_nodes[0].node_id)
    pipe(spl, spl.output_nodes[0].node_id, ag1, ag1.input_nodes[0].node_id)
    pipe(spl, spl.output_nodes[1].node_id, ag2, ag2.input_nodes[0].node_id)
    pipe(ag1, ag1.output_nodes[0].node_id, cmb, cmb.input_nodes[0].node_id)
    pipe(ag2, ag2.output_nodes[0].node_id, cmb, cmb.input_nodes[1].node_id)
    pipe(cmb, cmb.output_nodes[0].node_id, end, end.input_nodes[0].node_id)

    return p, {"inp": inp, "spl": spl, "ag1": ag1, "ag2": ag2, "cmb": cmb, "end": end}


# ---------------------------------------------------------------------------
# topological_sort
# ---------------------------------------------------------------------------

class TestTopologicalSort:
    def test_single_block(self):
        p = Pipeline()
        b = UserInputBlock()
        p.add_block(b)
        order = topological_sort(p)
        assert order == [b.block_id]

    def test_linear_chain_order(self):
        p, bids = linear_pipeline(3)
        order = topological_sort(p)
        # Each block must come before those it feeds into
        assert order.index(bids[0]) < order.index(bids[1])
        assert order.index(bids[1]) < order.index(bids[2])

    def test_all_blocks_present(self):
        p, bids = linear_pipeline(5)
        order = topological_sort(p)
        assert set(order) == set(bids)

    def test_fan_out_and_merge(self):
        p, blocks = fan_out_pipeline()
        order = topological_sort(p)
        inp_i = order.index(blocks["inp"].block_id)
        spl_i = order.index(blocks["spl"].block_id)
        ag1_i = order.index(blocks["ag1"].block_id)
        ag2_i = order.index(blocks["ag2"].block_id)
        cmb_i = order.index(blocks["cmb"].block_id)
        end_i = order.index(blocks["end"].block_id)

        assert inp_i < spl_i
        assert spl_i < ag1_i
        assert spl_i < ag2_i
        assert ag1_i < cmb_i
        assert ag2_i < cmb_i
        assert cmb_i < end_i

    def test_cycle_raises(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a)
        p.add_block(b)
        # A→B and B→A  =  cycle
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        with pytest.raises(CycleError):
            topological_sort(p)

    def test_disconnected_blocks_included(self):
        """Two isolated blocks with no pipes — both should appear in the order."""
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a)
        p.add_block(b)
        order = topological_sort(p)
        assert set(order) == {a.block_id, b.block_id}


# ---------------------------------------------------------------------------
# find_start_blocks / find_end_blocks
# ---------------------------------------------------------------------------

class TestStartEndBlocks:
    def test_linear_start_and_end(self):
        p, bids = linear_pipeline(3)
        starts = find_start_blocks(p)
        ends = find_end_blocks(p)
        assert starts == [bids[0]]
        assert ends == [bids[2]]

    def test_isolated_block_is_both_start_and_end(self):
        p = Pipeline()
        b = UserInputBlock()
        p.add_block(b)
        assert b.block_id in find_start_blocks(p)
        assert b.block_id in find_end_blocks(p)

    def test_fan_out_start_and_end(self):
        p, blocks = fan_out_pipeline()
        starts = find_start_blocks(p)
        ends = find_end_blocks(p)
        assert blocks["inp"].block_id in starts
        assert blocks["end"].block_id in ends


# ---------------------------------------------------------------------------
# validate_pipeline
# ---------------------------------------------------------------------------

class TestValidatePipeline:
    def test_valid_pipeline_no_errors(self):
        p, _ = linear_pipeline(2)
        assert validate_pipeline(p) == []

    def test_empty_pipeline_error(self):
        p = Pipeline()
        errors = validate_pipeline(p)
        assert any("no blocks" in e.lower() for e in errors)

    def test_cycle_detected(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a)
        p.add_block(b)
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        errors = validate_pipeline(p)
        assert any("cycle" in e.lower() for e in errors)


# ---------------------------------------------------------------------------
# execution_layers
# ---------------------------------------------------------------------------

class TestExecutionLayers:
    def test_linear_has_n_layers(self):
        p, _ = linear_pipeline(3)
        layers = execution_layers(p)
        assert len(layers) == 3

    def test_fan_out_agents_in_same_layer(self):
        p, blocks = fan_out_pipeline()
        layers = execution_layers(p)
        # Find which layer ag1 and ag2 are in
        ag1_layer = next(i for i, layer in enumerate(layers)
                         if blocks["ag1"].block_id in layer)
        ag2_layer = next(i for i, layer in enumerate(layers)
                         if blocks["ag2"].block_id in layer)
        assert ag1_layer == ag2_layer

    def test_all_blocks_in_layers(self):
        p, blocks = fan_out_pipeline()
        layers = execution_layers(p)
        all_ids = {bid for layer in layers for bid in layer}
        assert all_ids == set(p.blocks.keys())

    def test_isolated_blocks_single_layer(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a)
        p.add_block(b)
        layers = execution_layers(p)
        assert len(layers) == 1
        assert set(layers[0]) == {a.block_id, b.block_id}


# ---------------------------------------------------------------------------
# Helpers for loop tests
# ---------------------------------------------------------------------------

def _pipe(p, src, src_node, tgt, tgt_node):
    p.add_pipe(ConnectorPipe(src.block_id, src_node, tgt.block_id, tgt_node))


def simple_loop_pipeline(max_iterations=3):
    """
    UserInput → LoopController → PassThrough → LoopController (back-edge)
                LoopController.exit → (nothing)

    Returns (pipeline, entry_block, loop_ctrl, body_block).
    """
    from harness_core.blocks.user_input_block import UserInputBlock

    p  = Pipeline(name="Loop")
    ui = UserInputBlock(name="Entry")
    ui.user_text = "hello"
    lc = LoopControllerBlock(name="LC", max_iterations=max_iterations)
    pt = UserInputBlock(name="Body")   # cheap stand-in for a body block
    pt.user_text = "body"

    for b in [ui, lc, pt]:
        p.add_block(b)

    # Entry → LoopController input
    _pipe(p, ui, ui.output_nodes[0].node_id, lc, lc.input_nodes[0].node_id)
    # LoopController loop-body output → Body input
    _pipe(p, lc, lc.output_nodes[0].node_id, pt, pt.input_nodes[0].node_id)
    # Body output → LoopController input (back-edge)
    _pipe(p, pt, pt.output_nodes[0].node_id, lc, lc.input_nodes[0].node_id)

    return p, ui, lc, pt


# ---------------------------------------------------------------------------
# find_sccs
# ---------------------------------------------------------------------------

class TestFindSccs:
    def test_linear_pipeline_all_singletons(self):
        p, _ = linear_pipeline(3)
        sccs = find_sccs(p)
        # All SCCs should be singletons (no cycles)
        assert all(len(scc) == 1 for scc in sccs)
        assert len(sccs) == 3

    def test_two_node_cycle_detected(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a); p.add_block(b)
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        sccs = find_sccs(p)
        multi = [scc for scc in sccs if len(scc) > 1]
        assert len(multi) == 1
        assert set(multi[0]) == {a.block_id, b.block_id}

    def test_loop_pipeline_scc_found(self):
        p, ui, lc, pt = simple_loop_pipeline()
        sccs = find_sccs(p)
        multi = [scc for scc in sccs if len(scc) > 1]
        # LC and pt form a loop; ui is standalone
        assert len(multi) == 1
        assert set(multi[0]) == {lc.block_id, pt.block_id}

    def test_all_blocks_covered(self):
        p, ui, lc, pt = simple_loop_pipeline()
        sccs = find_sccs(p)
        all_bids = {bid for scc in sccs for bid in scc}
        assert all_bids == set(p.blocks.keys())


# ---------------------------------------------------------------------------
# execution_plan
# ---------------------------------------------------------------------------

class TestExecutionPlan:
    def test_acyclic_returns_flat_list_of_strings(self):
        p, bids = linear_pipeline(3)
        plan = execution_plan(p)
        assert all(isinstance(item, str) for item in plan)

    def test_acyclic_order_respected(self):
        p, bids = linear_pipeline(3)
        plan = execution_plan(p)
        assert plan.index(bids[0]) < plan.index(bids[1])
        assert plan.index(bids[1]) < plan.index(bids[2])

    def test_loop_pipeline_contains_scc_list(self):
        p, ui, lc, pt = simple_loop_pipeline()
        plan = execution_plan(p)
        # One item should be a list (the SCC)
        loop_items = [item for item in plan if isinstance(item, list)]
        assert len(loop_items) == 1
        assert set(loop_items[0]) == {lc.block_id, pt.block_id}

    def test_entry_before_loop_scc(self):
        p, ui, lc, pt = simple_loop_pipeline()
        plan = execution_plan(p)
        entry_idx = next(i for i, item in enumerate(plan)
                         if item == ui.block_id)
        loop_idx  = next(i for i, item in enumerate(plan)
                         if isinstance(item, list))
        assert entry_idx < loop_idx

    def test_all_blocks_in_plan(self):
        p, ui, lc, pt = simple_loop_pipeline()
        plan = execution_plan(p)
        all_bids = set()
        for item in plan:
            if isinstance(item, str):
                all_bids.add(item)
            else:
                all_bids.update(item)
        assert all_bids == set(p.blocks.keys())


# ---------------------------------------------------------------------------
# find_back_edge_ids
# ---------------------------------------------------------------------------

class TestFindBackEdgeIds:
    def test_no_back_edges_in_linear(self):
        p, _ = linear_pipeline(3)
        assert find_back_edge_ids(p) == set()

    def test_back_edge_identified_in_loop(self):
        p, ui, lc, pt = simple_loop_pipeline()
        back_ids = find_back_edge_ids(p)
        # Only the pipe pt → lc is a back-edge
        assert len(back_ids) == 1
        back_pipe = p.pipes[next(iter(back_ids))]
        assert back_pipe.source_block_id == pt.block_id
        assert back_pipe.target_block_id == lc.block_id


# ---------------------------------------------------------------------------
# validate_pipeline — loop-aware
# ---------------------------------------------------------------------------

class TestValidatePipelineLoops:
    def test_valid_loop_no_errors(self):
        p, ui, lc, pt = simple_loop_pipeline()
        assert validate_pipeline(p) == []

    def test_bare_cycle_rejected(self):
        p = Pipeline()
        a = UserInputBlock(name="A")
        b = UserInputBlock(name="B")
        p.add_block(a); p.add_block(b)
        p.add_pipe(ConnectorPipe(a.block_id, a.output_nodes[0].node_id,
                                 b.block_id, b.input_nodes[0].node_id))
        p.add_pipe(ConnectorPipe(b.block_id, b.output_nodes[0].node_id,
                                 a.block_id, a.input_nodes[0].node_id))
        errors = validate_pipeline(p)
        assert any("cycle" in e.lower() for e in errors)
        assert any("loop controller" in e.lower() for e in errors)

    def test_loop_with_no_entry_rejected(self):
        # Pure cycle with no external start block
        p  = Pipeline()
        lc = LoopControllerBlock(name="LC")
        pt = UserInputBlock(name="Body")
        pt.user_text = "x"
        p.add_block(lc); p.add_block(pt)
        _pipe(p, lc, lc.output_nodes[0].node_id, pt, pt.input_nodes[0].node_id)
        _pipe(p, pt, pt.output_nodes[0].node_id, lc, lc.input_nodes[0].node_id)
        errors = validate_pipeline(p)
        assert any("start" in e.lower() for e in errors)

    def test_multiple_controllers_in_one_loop_rejected(self):
        p   = Pipeline()
        lc1 = LoopControllerBlock(name="LC1")
        lc2 = LoopControllerBlock(name="LC2")
        p.add_block(lc1); p.add_block(lc2)
        _pipe(p, lc1, lc1.output_nodes[0].node_id, lc2, lc2.input_nodes[0].node_id)
        _pipe(p, lc2, lc2.output_nodes[0].node_id, lc1, lc1.input_nodes[0].node_id)
        errors = validate_pipeline(p)
        assert any("2" in e or "multiple" in e.lower() or "two" in e.lower()
                   or "loop controller" in e.lower() for e in errors)
