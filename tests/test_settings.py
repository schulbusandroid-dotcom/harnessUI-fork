"""
tests/test_settings.py — Unit tests for the Settings class.
"""

import json
import os
import pytest
from harness_data.settings import Settings, DEFAULTS


class TestSettingsLoad:
    def test_defaults_when_no_file(self, tmp_path):
        path = str(tmp_path / "settings.json")
        s = Settings.load(path)
        for key, val in DEFAULTS.items():
            assert s.get(key) == val

    def test_loads_existing_file(self, tmp_path):
        path = str(tmp_path / "settings.json")
        with open(path, "w") as f:
            json.dump({"endpoint_url": "http://myserver:5678/v1", "model_name": "llama-3"}, f)
        s = Settings.load(path)
        assert s.get("endpoint_url") == "http://myserver:5678/v1"
        assert s.get("model_name") == "llama-3"

    def test_merges_missing_keys_with_defaults(self, tmp_path):
        """A file with only some keys should still return defaults for the rest."""
        path = str(tmp_path / "settings.json")
        with open(path, "w") as f:
            json.dump({"model_name": "custom"}, f)
        s = Settings.load(path)
        assert s.get("model_name") == "custom"
        assert s.get("endpoint_url") == DEFAULTS["endpoint_url"]
        assert s.get("max_retries") == DEFAULTS["max_retries"]

    def test_corrupt_file_returns_defaults(self, tmp_path):
        path = str(tmp_path / "settings.json")
        with open(path, "w") as f:
            f.write("NOT JSON {{{{")
        s = Settings.load(path)
        assert s.get("endpoint_url") == DEFAULTS["endpoint_url"]

    def test_wrong_root_type_returns_defaults(self, tmp_path):
        path = str(tmp_path / "settings.json")
        with open(path, "w") as f:
            json.dump(["a", "list", "not", "a", "dict"], f)
        s = Settings.load(path)
        assert s.get("endpoint_url") == DEFAULTS["endpoint_url"]


class TestSettingsReadWrite:
    def test_get_known_key(self, tmp_path):
        s = Settings.load(str(tmp_path / "s.json"))
        assert s.get("theme") == "dark"

    def test_get_unknown_key_returns_none(self, tmp_path):
        s = Settings.load(str(tmp_path / "s.json"))
        assert s.get("nonexistent_key") is None

    def test_get_unknown_key_with_default(self, tmp_path):
        s = Settings.load(str(tmp_path / "s.json"))
        assert s.get("nonexistent_key", "fallback") == "fallback"

    def test_set_persists_to_disk(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set("model_name", "new-model")

        # Load fresh instance from disk — should see the change
        s2 = Settings.load(path)
        assert s2.get("model_name") == "new-model"

    def test_set_many(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set_many({"model_name": "batch-model", "max_retries": 7})
        s2 = Settings.load(path)
        assert s2.get("model_name") == "batch-model"
        assert s2.get("max_retries") == 7

    def test_set_unknown_key_accepted(self, tmp_path):
        """Forward-compatibility: unknown keys should be stored without error."""
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set("future_feature_flag", True)
        assert s.get("future_feature_flag") is True

    def test_all_returns_copy(self, tmp_path):
        s = Settings.load(str(tmp_path / "s.json"))
        d = s.all()
        d["endpoint_url"] = "mutated"
        # Original should be unchanged
        assert s.get("endpoint_url") == DEFAULTS["endpoint_url"]


class TestSettingsReset:
    def test_reset_to_defaults(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set("model_name", "changed")
        s.set("max_retries", 99)
        s.reset_to_defaults()
        assert s.get("model_name") == DEFAULTS["model_name"]
        assert s.get("max_retries") == DEFAULTS["max_retries"]

    def test_reset_persists(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set("model_name", "changed")
        s.reset_to_defaults()
        s2 = Settings.load(path)
        assert s2.get("model_name") == DEFAULTS["model_name"]


class TestSettingsProperties:
    def test_convenience_properties(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        assert s.endpoint_url == DEFAULTS["endpoint_url"]
        assert s.model_name == DEFAULTS["model_name"]
        assert s.max_retries == DEFAULTS["max_retries"]
        assert isinstance(s.max_retries, int)
        assert s.retry_delay == DEFAULTS["retry_delay"]
        assert isinstance(s.retry_delay, float)
        assert s.stop_on_failure == DEFAULTS["stop_on_failure"]
        assert isinstance(s.stop_on_failure, bool)
        assert s.theme == "dark"

    def test_property_reflects_set(self, tmp_path):
        path = str(tmp_path / "s.json")
        s = Settings.load(path)
        s.set("endpoint_url", "http://newhost:9999/v1")
        assert s.endpoint_url == "http://newhost:9999/v1"
