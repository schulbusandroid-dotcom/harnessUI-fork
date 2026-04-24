"""
tests/test_task_manager.py — Unit tests for TaskManager.
"""

import os
import pytest
from harness_core.task_manager import TaskManager


def _tm(tmp_path, name="test-pipeline"):
    return TaskManager(
        pipeline_id="pipe-001",
        pipeline_name=name,
        tasks_dir=str(tmp_path),
    )


class TestTaskManagerState:
    def test_init_blocks(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b", "c"])
        for bid in ["a", "b", "c"]:
            assert tm.get_status(bid) == "pending"
            assert tm.get_retry_count(bid) == 0
            assert tm.get_error(bid) is None

    def test_set_status(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "running")
        assert tm.get_status("a") == "running"
        tm.set_status("a", "done")
        assert tm.get_status("a") == "done"

    def test_set_status_with_error(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "failed", error="Oops")
        assert tm.get_error("a") == "Oops"

    def test_increment_retry(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        assert tm.increment_retry("a") == 1
        assert tm.increment_retry("a") == 2
        assert tm.get_retry_count("a") == 2

    def test_summary(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b", "c"])
        tm.set_status("a", "done")
        tm.set_status("b", "failed")
        s = tm.summary()
        assert s.get("done") == 1
        assert s.get("failed") == 1
        assert s.get("pending") == 1

    def test_completed_block_ids(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b", "c"])
        tm.set_status("a", "done")
        tm.set_status("c", "done")
        completed = tm.completed_block_ids()
        assert set(completed) == {"a", "c"}

    def test_unknown_block_returns_none(self, tmp_path):
        tm = _tm(tmp_path)
        assert tm.get_status("nonexistent") is None
        assert tm.get_retry_count("nonexistent") == 0
        assert tm.get_error("nonexistent") is None


class TestTaskManagerCompleteness:
    def test_is_complete_all_done(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b"])
        tm.set_status("a", "done")
        tm.set_status("b", "done")
        assert tm.is_complete() is True
        assert tm.is_incomplete() is False

    def test_is_complete_with_skipped(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b"])
        tm.set_status("a", "done")
        tm.set_status("b", "skipped")
        assert tm.is_complete() is True

    def test_is_incomplete_when_pending(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b"])
        tm.set_status("a", "done")
        # b is still pending
        assert tm.is_incomplete() is True

    def test_is_incomplete_when_failed(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "failed")
        assert tm.is_incomplete() is True

    def test_empty_task_manager_not_complete(self, tmp_path):
        tm = _tm(tmp_path)
        assert tm.is_complete() is False


class TestTaskManagerPersistence:
    def test_save_and_load(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b"])
        tm.set_status("a", "done")
        tm.set_status("b", "running")

        tm2 = TaskManager.load("pipe-001", tasks_dir=str(tmp_path))
        assert tm2 is not None
        assert tm2.get_status("a") == "done"
        assert tm2.get_status("b") == "running"
        assert tm2.pipeline_name == "test-pipeline"

    def test_load_missing_returns_none(self, tmp_path):
        result = TaskManager.load("nonexistent-id", tasks_dir=str(tmp_path))
        assert result is None

    def test_has_incomplete_task(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "running")
        assert TaskManager.has_incomplete_task("pipe-001", tasks_dir=str(tmp_path)) is True

    def test_has_incomplete_task_false_when_done(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "done")
        assert TaskManager.has_incomplete_task("pipe-001", tasks_dir=str(tmp_path)) is False

    def test_clear_deletes_file(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.set_status("a", "done")
        # File should exist now
        assert TaskManager.has_incomplete_task("pipe-001", tasks_dir=str(tmp_path)) is False
        TaskManager.clear("pipe-001", tasks_dir=str(tmp_path))
        assert TaskManager.load("pipe-001", tasks_dir=str(tmp_path)) is None

    def test_init_blocks_preserves_existing_state(self, tmp_path):
        """Re-initialising should not reset already-set statuses (resume support)."""
        tm = _tm(tmp_path)
        tm.init_blocks(["a", "b"])
        tm.set_status("a", "done")
        # Re-init — "a" should still be "done"
        tm.init_blocks(["a", "b"])
        assert tm.get_status("a") == "done"

    def test_retry_count_persisted(self, tmp_path):
        tm = _tm(tmp_path)
        tm.init_blocks(["a"])
        tm.increment_retry("a")
        tm.increment_retry("a")

        tm2 = TaskManager.load("pipe-001", tasks_dir=str(tmp_path))
        assert tm2.get_retry_count("a") == 2
