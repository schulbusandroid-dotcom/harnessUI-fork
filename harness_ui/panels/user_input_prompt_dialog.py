"""
ui/panels/user_input_prompt_dialog.py — Runtime prompt shown when a
UserInputBlock fires with no pre-filled text.

The user can type a message and click Send, or click Forward Empty to
let an empty message continue through the pipeline.
"""
from __future__ import annotations
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QTextEdit, QPushButton, QFrame,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont


class UserInputPromptDialog(QDialog):
    """
    Modal dialog asking the user to supply a message for an empty
    UserInputBlock at pipeline runtime.

    After exec(), read the .text property for the entered text (empty
    string if the user forwarded empty or closed the dialog).
    """

    def __init__(self, block_name: str, parent=None):
        super().__init__(parent)
        self._text: str = ""
        self.setWindowTitle("User Input Required")
        self.setMinimumWidth(440)
        self.setModal(True)
        self._setup_ui(block_name)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _setup_ui(self, block_name: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("User Input Required")
        title.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        title.setStyleSheet("color: #ccccdd;")
        layout.addWidget(title)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #44445a;")
        layout.addWidget(sep)

        desc = QLabel(
            f'Block <b style="color:#ccccdd">{block_name}</b> was triggered '
            "with no message.<br>"
            "Enter a message below, or click <i>Forward Empty</i> to send an empty input."
        )
        desc.setWordWrap(True)
        desc.setTextFormat(Qt.TextFormat.RichText)
        desc.setStyleSheet("color: #aaaabc; font-size: 9pt;")
        layout.addWidget(desc)

        self._edit = QTextEdit()
        self._edit.setPlaceholderText("Type your message here…")
        self._edit.setFixedHeight(120)
        self._edit.setStyleSheet("""
            QTextEdit {
                background: #2a2a3e; color: #ddddee;
                border: 1px solid #44445a; border-radius: 3px;
                padding: 6px; font-size: 9pt;
            }
            QTextEdit:focus { border: 1px solid #6666aa; }
        """)
        layout.addWidget(self._edit)

        layout.addStretch()

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #44445a;")
        layout.addWidget(sep2)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        forward_btn = QPushButton("Forward Empty")
        forward_btn.setStyleSheet("""
            QPushButton {
                background: #2a2a3e; color: #888899;
                border: 1px solid #44445a; border-radius: 4px;
                padding: 6px 14px; font-size: 9pt;
            }
            QPushButton:hover { color: #ccccdd; background: #33334e; }
        """)
        forward_btn.clicked.connect(self._on_forward_empty)

        send_btn = QPushButton("Send")
        send_btn.setDefault(True)
        send_btn.setStyleSheet("""
            QPushButton {
                background: #2980b9; color: #ffffff;
                border: 1px solid #2980b9; border-radius: 4px;
                padding: 6px 20px; font-size: 9pt;
            }
            QPushButton:hover { background: #3498db; border-color: #3498db; }
        """)
        send_btn.clicked.connect(self._on_send)

        btn_row.addWidget(forward_btn)
        btn_row.addStretch()
        btn_row.addWidget(send_btn)
        layout.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Button handlers
    # ------------------------------------------------------------------

    def _on_send(self) -> None:
        self._text = self._edit.toPlainText()
        self.accept()

    def _on_forward_empty(self) -> None:
        self._text = ""
        self.accept()

    # ------------------------------------------------------------------
    # Result access
    # ------------------------------------------------------------------

    @property
    def text(self) -> str:
        return self._text
