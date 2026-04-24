"""
data/settings.py — Application-wide settings, persisted to data/settings.json.

This is the single place the whole application reads defaults from.
Every component (UI panels, runner, agent blocks) reads from Settings
instead of hardcoding values, so the user only needs to configure
things once.

File location
-------------
data/settings.json  (next to this file)

Format
------
{
  "endpoint_url":    "http://localhost:1234/v1",
  "model_name":      "local-model",
  "max_retries":     3,
  "retry_delay":     1.0,
  "stop_on_failure": true,
  "theme":           "dark"
}

Usage
-----
from harness_data.settings import Settings

s = Settings.load()          # load from disk (or defaults if no file)
s.get("endpoint_url")        # read a value
s.set("model_name", "llama") # write a value (auto-saves)
s.reset_to_defaults()        # wipe back to factory defaults
"""

from __future__ import annotations
import json
import os
from typing import Any

SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "settings.json")

# Factory defaults — used when no settings.json exists yet,
# and as the fallback for any key that is missing from the file.
DEFAULTS: dict[str, Any] = {
    "endpoint_url":    "http://localhost:1234/v1",
    "model_name":      "local-model",
    "max_retries":     3,
    "retry_delay":     1.0,
    "stop_on_failure": True,
    "theme":           "dark",
}


class Settings:
    """
    Thin wrapper around a JSON settings file.

    All mutating methods (set, reset_to_defaults) save to disk immediately
    so settings are never lost between sessions.

    Unknown keys are accepted on write (forward-compatibility) and
    returned as-is on read.  Missing keys always fall back to DEFAULTS.
    """

    def __init__(self, data: dict[str, Any], path: str = SETTINGS_PATH):
        self._data: dict[str, Any] = data
        self._path: str = path

    # ------------------------------------------------------------------
    # Factory methods
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, path: str = SETTINGS_PATH) -> "Settings":
        """
        Load settings from disk.  If the file does not exist, or if it
        cannot be parsed, return a Settings object with factory defaults.
        """
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("settings.json root must be a JSON object")
                # Merge with defaults so new keys added in future versions
                # are available without wiping existing user settings.
                merged = {**DEFAULTS, **data}
                return cls(merged, path)
            except (json.JSONDecodeError, ValueError):
                # Corrupt file — start fresh with defaults
                instance = cls(dict(DEFAULTS), path)
                instance.save()
                return instance
        # No file yet — return defaults without writing (lazy creation)
        return cls(dict(DEFAULTS), path)

    @classmethod
    def load_from(cls, path: str) -> "Settings":
        """Load settings from a specific path (used in tests)."""
        return cls.load(path)

    # ------------------------------------------------------------------
    # Read / write
    # ------------------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        """
        Return the value for key.
        Falls back to DEFAULTS[key] if key not in loaded data,
        then to the supplied default if it's not in DEFAULTS either.
        """
        if key in self._data:
            return self._data[key]
        if key in DEFAULTS:
            return DEFAULTS[key]
        return default

    def set(self, key: str, value: Any) -> None:
        """Write a setting and immediately persist to disk."""
        self._data[key] = value
        self.save()

    def set_many(self, updates: dict[str, Any]) -> None:
        """Write multiple settings in one save round-trip."""
        self._data.update(updates)
        self.save()

    def all(self) -> dict[str, Any]:
        """Return a shallow copy of all current settings."""
        return dict(self._data)

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def reset_to_defaults(self) -> None:
        """Overwrite all settings with factory defaults and save."""
        self._data = dict(DEFAULTS)
        self.save()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self) -> None:
        """Write current settings to disk."""
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)

    # ------------------------------------------------------------------
    # Convenience properties for the most-used settings
    # ------------------------------------------------------------------

    @property
    def endpoint_url(self) -> str:
        return self.get("endpoint_url")

    @property
    def model_name(self) -> str:
        return self.get("model_name")

    @property
    def max_retries(self) -> int:
        return int(self.get("max_retries"))

    @property
    def retry_delay(self) -> float:
        return float(self.get("retry_delay"))

    @property
    def stop_on_failure(self) -> bool:
        return bool(self.get("stop_on_failure"))

    @property
    def theme(self) -> str:
        return self.get("theme")

    def __repr__(self) -> str:
        return f"<Settings path={self._path!r} keys={list(self._data.keys())}>"
