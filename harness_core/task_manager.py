"""
core/task_manager.py — Persists and restores pipeline execution state.

After every block status change, the task manager writes the current
execution state to a JSON file in data/tasks/. On startup, the runner
can check for an incomplete task file and offer to resume.

Task file location
------------------
data/tasks/<pipeline_id>.task.json

Task file format
----------------
{
    "pipeline_id":   "...",
    "pipeline_name": "...",
    "started_at":    "<iso-8601>",
    "updated_at":    "<iso-8601>",
    "block_states": {
        "<block_id>": {
            "status":      "pending|running|done|failed|skipped",
            "retry_count": 0,
            "error":       null | "error message string"
        }
    }
}

Resume logic
------------
A task is considered "incomplete" if any block has a status other than
"done" or "skipped". The runner checks this at startup and, if found,
can fast-forward past already-done blocks instead of re-running them.

Note: resuming a partially complete run re-uses the block status from
disk, but does NOT restore the in-memory pipe messages from the previous
run (those are runtime-only). Resuming is therefore best suited for
pipelines where early blocks are idempotent or their results are
deterministic. Phase 7 will add a UI prompt for this.
"""

from __future__ import annotations
import json
import os
from datetime import datetime, timezone

TASKS_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "tasks")

TERMINAL_STATUSES = {"done", "skipped"}
INCOMPLETE_STATUSES = {"pending", "running", "failed"}


def _task_path(pipeline_id: str, tasks_dir: str = TASKS_DIR) -> str:
    os.makedirs(tasks_dir, exist_ok=True)
    return os.path.join(tasks_dir, f"{pipeline_id}.task.json")


class TaskManager:
    """
    Tracks and persists the execution state of a single pipeline run.

    All mutating methods (set_status, increment_retry) auto-save to disk
    immediately so state is never lost even if the process is killed.
    """

    def __init__(
        self,
        pipeline_id: str,
        pipeline_name: str = "",
        tasks_dir: str = TASKS_DIR,
    ):
        self.pipeline_id = pipeline_id
        self.pipeline_name = pipeline_name
        self.tasks_dir = tasks_dir
        self.started_at: str = datetime.now(timezone.utc).isoformat()
        self.updated_at: str = self.started_at
        # block_id -> {"status", "retry_count", "error"}
        self.block_states: dict[str, dict] = {}

    # ------------------------------------------------------------------
    # State management
    # ------------------------------------------------------------------

    def init_blocks(self, block_ids: list[str]) -> None:
        """
        Initialise state entries for all blocks.
        Existing entries are preserved — this allows safe re-initialisation
        when resuming an interrupted run.
        """
        for bid in block_ids:
            if bid not in self.block_states:
                self.block_states[bid] = {
                    "status": "pending",
                    "retry_count": 0,
                    "error": None,
                }
        self.save()

    def set_status(
        self,
        block_id: str,
        status: str,
        error: str | None = None,
    ) -> None:
        """Update a block's status. Saves to disk immediately."""
        if block_id not in self.block_states:
            self.block_states[block_id] = {
                "status": status,
                "retry_count": 0,
                "error": error,
            }
        else:
            self.block_states[block_id]["status"] = status
            if error is not None:
                self.block_states[block_id]["error"] = error
        self.updated_at = datetime.now(timezone.utc).isoformat()
        self.save()

    def increment_retry(self, block_id: str) -> int:
        """Increment a block's retry counter and save. Returns new count."""
        if block_id not in self.block_states:
            self.block_states[block_id] = {
                "status": "running",
                "retry_count": 1,
                "error": None,
            }
        else:
            self.block_states[block_id]["retry_count"] += 1
        self.updated_at = datetime.now(timezone.utc).isoformat()
        self.save()
        return self.block_states[block_id]["retry_count"]

    def get_status(self, block_id: str) -> str | None:
        """Return the persisted status for a block, or None if not found."""
        entry = self.block_states.get(block_id)
        return entry["status"] if entry else None

    def get_retry_count(self, block_id: str) -> int:
        entry = self.block_states.get(block_id)
        return entry["retry_count"] if entry else 0

    def get_error(self, block_id: str) -> str | None:
        entry = self.block_states.get(block_id)
        return entry.get("error") if entry else None

    # ------------------------------------------------------------------
    # Resume helpers
    # ------------------------------------------------------------------

    def is_complete(self) -> bool:
        """Return True if every block has reached a terminal status."""
        if not self.block_states:
            return False
        return all(
            s["status"] in TERMINAL_STATUSES
            for s in self.block_states.values()
        )

    def is_incomplete(self) -> bool:
        """Return True if any block has a non-terminal status."""
        return any(
            s["status"] in INCOMPLETE_STATUSES
            for s in self.block_states.values()
        )

    def completed_block_ids(self) -> list[str]:
        """Return block_ids that have already reached 'done' status."""
        return [
            bid for bid, s in self.block_states.items()
            if s["status"] == "done"
        ]

    def summary(self) -> dict[str, int]:
        """Return a count of blocks in each status."""
        counts: dict[str, int] = {}
        for s in self.block_states.values():
            status = s["status"]
            counts[status] = counts.get(status, 0) + 1
        return counts

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self) -> None:
        """Write the current state to disk."""
        path = _task_path(self.pipeline_id, self.tasks_dir)
        data = {
            "pipeline_id": self.pipeline_id,
            "pipeline_name": self.pipeline_name,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "block_states": self.block_states,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(
        cls,
        pipeline_id: str,
        tasks_dir: str = TASKS_DIR,
    ) -> "TaskManager | None":
        """
        Load a saved task file. Returns None if no file exists.
        """
        path = _task_path(pipeline_id, tasks_dir)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        tm = cls(
            pipeline_id=data["pipeline_id"],
            pipeline_name=data.get("pipeline_name", ""),
            tasks_dir=tasks_dir,
        )
        tm.started_at = data["started_at"]
        tm.updated_at = data["updated_at"]
        tm.block_states = data["block_states"]
        return tm

    @classmethod
    def has_incomplete_task(
        cls,
        pipeline_id: str,
        tasks_dir: str = TASKS_DIR,
    ) -> bool:
        """Return True if a task file exists and has unfinished blocks."""
        tm = cls.load(pipeline_id, tasks_dir)
        return tm is not None and tm.is_incomplete()

    @classmethod
    def clear(
        cls,
        pipeline_id: str,
        tasks_dir: str = TASKS_DIR,
    ) -> None:
        """Delete the task file for a pipeline (called after a clean run)."""
        path = _task_path(pipeline_id, tasks_dir)
        if os.path.exists(path):
            os.remove(path)

    def __repr__(self) -> str:
        summary = self.summary()
        return f"<TaskManager pipeline={self.pipeline_id[:8]} states={summary}>"
