"""
main.py — Entry point for the Agent Harness application.

Run with:  python main.py

All packages use the prefix "harness_" (harness_core, harness_ui,
harness_data) to avoid any collision with globally installed packages
that have generic names like "ui" or "core".
"""

import sys
import os

# Ensure the project root is on sys.path so local packages are found.
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from PyQt6.QtWidgets import QApplication
from harness_ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Agent Harness")
    app.setOrganizationName("AgentHarness")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
