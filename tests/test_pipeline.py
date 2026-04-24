"""
tests/test_pipeline.py — Unit tests for Pipeline and pipeline_store.
"""

import os
import pytest
from harness_core.pipeline import Pipeline
from harness_core.blocks.user_input_block import UserInputBlock
from harness_core.blocks.agent_block import AgentBlock
from harness_core.blocks.splitter_block import SplitterBlock
from harness_core.blocks.combine_block import CombineBlock
from harness_core.blocks.connector_pipe import ConnectorPipe
import harness_data.pipeline_store as store


def _make_simple_pipeline(name="Test") -> Pipeline:
    p = Pipeline(name=name)
    ub = UserInputBlock(name="Input")
    ab = AgentBlock(name="Agent")
    pipe = ConnectorPipe(
        source_block_id=ub.block_id,
        source_node_id=ub.output_nodes[0].node_id,
        target_block_id=ab.block_id,
        target_node_id=ab.input_nodes[0].node_id,
    )
    p.add_block(ub)
    p.add_block(ab)
    p.add_pipe(pipe)
    return p


class TestPipeline:
    def test_add_and_remove_block(self):
        p = Pipeline()
        b = UserInputBlock()
        p.add_block(b)
        assert b.block_id in p.blocks
        p.remove_block(b.block_id)
        assert b.block_id not in p.blocks

    def test_remove_block_removes_connected_pipes(self):
        p = _make_simple_pipeline()
        block_ids = list(p.blocks.keys())
        pipe_count_before = len(p.pipes)
        assert pipe_count_before == 1
        p.remove_block(block_ids[0])
        assert len(p.pipes) == 0

    def test_pipes_into(self):
        p = _make_simple_pipeline()
        agent_id = [b.block_id for b in p.blocks.values() if b.BLOCK_TYPE == "agent"][0]
        pipes = p.pipes_into(agent_id)
        assert len(pipes) == 1

    def test_pipes_from(self):
        p = _make_simple_pipeline()
        input_id = [b.block_id for b in p.blocks.values() if b.BLOCK_TYPE == "user_input"][0]
        pipes = p.pipes_from(input_id)
        assert len(pipes) == 1

    def test_serialise_round_trip(self):
        p = _make_simple_pipeline("My Pipeline")
        d = p.to_dict()
        p2 = Pipeline.from_dict(d)
        assert p2.pipeline_id == p.pipeline_id
        assert p2.name == "My Pipeline"
        assert len(p2.blocks) == 2
        assert len(p2.pipes) == 1

    def test_block_types_preserved_after_load(self):
        p = Pipeline()
        p.add_block(SplitterBlock(num_outputs=3))
        p.add_block(CombineBlock(num_inputs=3))
        d = p.to_dict()
        p2 = Pipeline.from_dict(d)
        types = {b.BLOCK_TYPE for b in p2.blocks.values()}
        assert "splitter" in types
        assert "combine" in types

    def test_node_ids_preserved_after_round_trip(self):
        p = _make_simple_pipeline()
        original_nodes = {
            nid
            for b in p.blocks.values()
            for n in b.input_nodes + b.output_nodes
            for nid in [n.node_id]
        }
        d = p.to_dict()
        p2 = Pipeline.from_dict(d)
        restored_nodes = {
            nid
            for b in p2.blocks.values()
            for n in b.input_nodes + b.output_nodes
            for nid in [n.node_id]
        }
        assert original_nodes == restored_nodes


class TestPipelineStore:
    def test_save_and_load(self, tmp_path, monkeypatch):
        monkeypatch.setattr(store, "PIPELINES_DIR", str(tmp_path))
        monkeypatch.setattr(store, "INDEX_FILE", str(tmp_path / "index.json"))

        p = _make_simple_pipeline("Store Test")
        path = store.save(p)
        assert os.path.exists(path)

        p2 = store.load(p.pipeline_id)
        assert p2.name == "Store Test"
        assert len(p2.blocks) == 2

    def test_list_pipelines(self, tmp_path, monkeypatch):
        monkeypatch.setattr(store, "PIPELINES_DIR", str(tmp_path))
        monkeypatch.setattr(store, "INDEX_FILE", str(tmp_path / "index.json"))

        p1 = _make_simple_pipeline("Alpha")
        p2 = _make_simple_pipeline("Beta")
        store.save(p1)
        store.save(p2)

        listings = store.list_pipelines()
        names = {e["name"] for e in listings}
        assert "Alpha" in names
        assert "Beta" in names

    def test_delete(self, tmp_path, monkeypatch):
        monkeypatch.setattr(store, "PIPELINES_DIR", str(tmp_path))
        monkeypatch.setattr(store, "INDEX_FILE", str(tmp_path / "index.json"))

        p = _make_simple_pipeline("Delete Me")
        store.save(p)
        assert store.exists(p.pipeline_id)

        store.delete(p.pipeline_id)
        assert not store.exists(p.pipeline_id)
        assert p.pipeline_id not in {e["pipeline_id"] for e in store.list_pipelines()}

    def test_load_missing_raises(self, tmp_path, monkeypatch):
        monkeypatch.setattr(store, "PIPELINES_DIR", str(tmp_path))
        monkeypatch.setattr(store, "INDEX_FILE", str(tmp_path / "index.json"))

        with pytest.raises(FileNotFoundError):
            store.load("nonexistent-pipeline-id")
