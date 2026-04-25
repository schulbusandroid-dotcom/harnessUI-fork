"""
ui/panels/permission_dialog.py — Runtime dialog shown when a tool requires
user approval before executing.

Mirrors UserInputPromptDialog in layout and style so both dialogs feel like
part of the same system. The runner thread blocks until grant_permission()
is called on the RunThread with the user's choice.
"""
from __future__ import annotations
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QTextEdit, QPushButton, QFrame,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont


class PermissionDialog(QDialog):
    """
    Modal dialog asking the user to allow or deny a tool action.

    After exec(), read .allowed to get the user's decision.
    Closing the dialog without choosing counts as a denial.
    """

    def __init__(
        self,
        tool_name: str,
        description: str,
        details: str,
        parent=None,
    ):
        super().__init__(parent)
        self._allowed = False
        self.setWindowTitle("Tool Permission Required")
        self.setMinimumWidth(460)
        self.setModal(True)
        self._setup_ui(tool_name, description, details)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _setup_ui(self, tool_name: str, description: str, details: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("Tool Permission Required")
        title.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        title.setStyleSheet("color: #ccccdd;")
        layout.addWidget(title)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        desc_text = (
            f'The agent wants to use tool '
            f'<b style="color:#ccccdd">{tool_name}</b>.<br>'
            f'{description}'
        )
        desc = QLabel(desc_text)
        desc.setWordWrap(True)
        desc.setTextFormat(Qt.TextFormat.RichText)
        desc.setStyleSheet("color: #aaaabc; font-size: 9pt;")
        layout.addWidget(desc)

        if details:
            detail_box = QTextEdit()
            detail_box.setReadOnly(True)
            detail_box.setPlainText(details)
            detail_box.setFixedHeight(90)
            detail_box.setStyleSheet("""
                QTextEdit {
                    background: #1e1e2e; color: #ccccdd;
                    border: 1px solid #44445a; border-radius: 3px;
                    padding: 6px; font-size: 9pt; font-family: monospace;
                }
            """)
            layout.addWidget(detail_box)

        layout.addStretch()

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #44445a;")
        layout.addWidget(sep2)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        deny_btn = QPushButton("Deny")
        deny_btn.setStyleSheet("""
            QPushButton {
                background: #2a2a3e; color: #cc6666;
                border: 1px solid #cc6666; border-radius: 4px;
                padding: 6px 20px; font-size: 9pt;
            }
            QPushButton:hover { background: #3a2a2e; color: #dd8888; border-color: #dd8888; }
        """)
        deny_btn.clicked.connect(self._on_deny)

        allow_btn = QPushButton("Allow")
        allow_btn.setDefault(True)
        allow_btn.setStyleSheet("""
            QPushButton {
                background: #27ae60; color: #ffffff;
                border: 1px solid #27ae60; border-radius: 4px;
                padding: 6px 20px; font-size: 9pt;
            }
            QPushButton:hover { background: #2ecc71; border-color: #2ecc71; }
        """)
        allow_btn.clicked.connect(self._on_allow)

        btn_row.addWidget(deny_btn)
        btn_row.addStretch()
        btn_row.addWidget(allow_btn)
        layout.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Button handlers
    # ------------------------------------------------------------------

    def _on_allow(self) -> None:
        self._allowed = True
        self.accept()

    def _on_deny(self) -> None:
        self._allowed = False
        self.reject()

    # ------------------------------------------------------------------
    # Result access
    # ------------------------------------------------------------------

    @property
    def allowed(self) -> bool:
        return self._allowed
