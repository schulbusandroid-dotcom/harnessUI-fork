"""
ui/panels/settings_dialog.py — Modal dialog for editing application settings.

Opens from the toolbar Settings… button.
On OK: calls settings.set_many() so new values take effect on the next run.
On Cancel: discards all changes.
On Reset: restores factory defaults and repopulates the form.
"""

from __future__ import annotations
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QSpinBox, QDoubleSpinBox,
    QCheckBox, QPushButton, QFrame, QDialogButtonBox,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from harness_data.settings import Settings, DEFAULTS


class SettingsDialog(QDialog):
    """
    Modal settings form.

    Parameters
    ----------
    settings : Settings — the application Settings instance to read from
               and write to on OK.
    parent   : optional parent widget for positioning.
    """

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(400)
        self.setModal(True)
        self._setup_ui()
        self._populate()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # Title
        title = QLabel("Application Settings")
        title.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        title.setStyleSheet("color: #ccccdd;")
        layout.addWidget(title)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        # Form
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setSpacing(8)
        layout.addLayout(form)

        style = """
            QLineEdit, QSpinBox, QDoubleSpinBox {
                background: #2a2a3e; color: #ddddee;
                border: 1px solid #44445a; border-radius: 3px;
                padding: 4px 8px; font-size: 9pt;
            }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border: 1px solid #6666aa;
            }
            QCheckBox { color: #ddddee; font-size: 9pt; }
            QCheckBox::indicator { width: 14px; height: 14px; }
        """
        self.setStyleSheet(self.styleSheet() + style)

        def lbl(text):
            l = QLabel(text)
            l.setStyleSheet("color: #888899; font-size: 9pt;")
            return l

        # Endpoint URL
        self._url = QLineEdit()
        self._url.setPlaceholderText("http://localhost:1234/v1")
        form.addRow(lbl("Endpoint URL"), self._url)

        # Model name
        self._model = QLineEdit()
        self._model.setPlaceholderText("local-model")
        form.addRow(lbl("Model Name"), self._model)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #33334a;")
        layout.addWidget(sep2)

        form2 = QFormLayout()
        form2.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form2.setSpacing(8)
        layout.addLayout(form2)

        # Max retries
        self._retries = QSpinBox()
        self._retries.setRange(0, 20)
        self._retries.setSuffix(" attempts")
        form2.addRow(lbl("Max Retries"), self._retries)

        # Retry delay
        self._delay = QDoubleSpinBox()
        self._delay.setRange(0.0, 60.0)
        self._delay.setSingleStep(0.5)
        self._delay.setSuffix(" s")
        form2.addRow(lbl("Retry Delay"), self._delay)

        # Stop on failure
        self._stop_on_fail = QCheckBox("Stop pipeline on first block failure")
        form2.addRow(lbl("On Failure"), self._stop_on_fail)

        layout.addStretch()

        # Buttons
        sep3 = QFrame()
        sep3.setFrameShape(QFrame.Shape.HLine)
        sep3.setStyleSheet("color: #44445a;")
        layout.addWidget(sep3)

        btn_row = QHBoxLayout()

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet("""
            QPushButton { background: #2a2a3e; color: #888899;
                          border: 1px solid #44445a; border-radius: 4px;
                          padding: 6px 12px; font-size: 9pt; }
            QPushButton:hover { color: #ccccdd; background: #33334e; }
        """)
        reset_btn.clicked.connect(self._on_reset)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        buttons.setStyleSheet("""
            QPushButton { background: #2a2a3e; color: #ccccdd;
                          border: 1px solid #44445a; border-radius: 4px;
                          padding: 6px 16px; font-size: 9pt; }
            QPushButton:hover { background: #33334e; }
            QPushButton[text="OK"] { background: #2980b9; border-color: #2980b9; }
            QPushButton[text="OK"]:hover { background: #3498db; }
        """)
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        btn_row.addWidget(buttons)

        layout.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Data flow
    # ------------------------------------------------------------------

    def _populate(self) -> None:
        """Fill the form from current settings."""
        self._url.setText(self._settings.endpoint_url)
        self._model.setText(self._settings.model_name)
        self._retries.setValue(self._settings.max_retries)
        self._delay.setValue(self._settings.retry_delay)
        self._stop_on_fail.setChecked(self._settings.stop_on_failure)

    def _on_ok(self) -> None:
        """Save settings and close."""
        self._settings.set_many({
            "endpoint_url":    self._url.text().strip(),
            "model_name":      self._model.text().strip(),
            "max_retries":     self._retries.value(),
            "retry_delay":     self._delay.value(),
            "stop_on_failure": self._stop_on_fail.isChecked(),
        })
        self.accept()

    def _on_reset(self) -> None:
        """Reset to factory defaults and repopulate the form."""
        self._settings.reset_to_defaults()
        self._populate()
