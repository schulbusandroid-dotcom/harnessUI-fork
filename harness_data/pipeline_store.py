"""
data/pipeline_store.py — Save and load pipelines as JSON files.

Each pipeline is stored as a single JSON file:
    data/pipelines/<pipeline_name>.json

The store also maintains a simple index file (index.json) that lists
all known pipelines so the UI can populate a "load" menu without
reading every file.
"""

from __future__ import annotations
import json
import os
import re

from harness_core.pipeline import Pipeline

PIPELINES_DIR = os.path.join(os.path.dirname(__file__), "pipelines")
INDEX_FILE = os.path.join(PIPELINES_DIR, "index.json")


def _ensure_dir() -> None:
    os.makedirs(PIPELINES_DIR, exist_ok=True)


def _safe_filename(name: str) -> str:
    """Turn a pipeline name into a safe filename (no special chars)."""
    return re.sub(r"[^\w\-]", "_", name).strip("_") or "pipeline"


def _pipeline_path(pipeline_id: str) -> str:
    return os.path.join(PIPELINES_DIR, f"{pipeline_id}.json")


# ---------------------------------------------------------------------------
# Index helpers
# ---------------------------------------------------------------------------

def _load_index() -> dict[str, str]:
    """Return dict of pipeline_id -> pipeline_name from the index file."""
    if not os.path.exists(INDEX_FILE):
        return {}
    with open(INDEX_FILE, encoding="utf-8") as f:
        return json.load(f)


def _save_index(index: dict[str, str]) -> None:
    _ensure_dir()
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def save(pipeline: Pipeline) -> str:
    """
    Persist a pipeline to disk. Returns the file path written.
    Creates or overwrites the file for this pipeline_id.
    """
    _ensure_dir()
    path = _pipeline_path(pipeline.pipeline_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pipeline.to_dict(), f, indent=2)

    # Update index
    index = _load_index()
    index[pipeline.pipeline_id] = pipeline.name
    _save_index(index)

    return path


def load(pipeline_id: str) -> Pipeline:
    """Load a pipeline from disk by its pipeline_id. Raises FileNotFoundError if missing."""
    path = _pipeline_path(pipeline_id)
    if not os.path.exists(path):
        raise FileNotFoundError(f"No pipeline file found for id: {pipeline_id}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return Pipeline.from_dict(data)


def delete(pipeline_id: str) -> None:
    """Delete a pipeline file and remove it from the index."""
    path = _pipeline_path(pipeline_id)
    if os.path.exists(path):
        os.remove(path)
    index = _load_index()
    index.pop(pipeline_id, None)
    _save_index(index)


def list_pipelines() -> list[dict[str, str]]:
    """
    Return a list of dicts describing all known pipelines.
    Each dict has keys: pipeline_id, name.
    """
    index = _load_index()
    return [
        {"pipeline_id": pid, "name": name}
        for pid, name in index.items()
    ]


def exists(pipeline_id: str) -> bool:
    """Return True if a pipeline file exists for this id."""
    return os.path.exists(_pipeline_path(pipeline_id))
