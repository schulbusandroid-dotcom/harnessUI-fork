"""
conftest.py — pytest root configuration for Agent Harness.

pytest finds and runs this automatically before any tests.

- Adds the project root to sys.path so "from harness_core.xxx import yyy"
  resolves to the local packages.
- Tells pytest to ignore the manual smoke-test scripts at the root
  (test_lm_studio.py, test_integration.py) — these are run with
  "python test_lm_studio.py <message>", not with pytest.

Run all tests:
    python -m pytest

Run one file verbosely:
    python -m pytest tests/test_phase5_core.py -v
"""

import sys
import os

# Ensure local packages are found before any globally installed ones
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Tell pytest not to collect the manual smoke-test scripts
collect_ignore = ["test_lm_studio.py", "test_integration.py"]
