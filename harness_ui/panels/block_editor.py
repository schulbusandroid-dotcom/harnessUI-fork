"""
ui/panels/block_editor.py — Form panel for editing a selected block's properties.

Shown in the left dock when a block is selected on the canvas.
Fields are generated based on block type; changes write directly back to
the core block object — no "Apply" button needed.

Supported block types and their fields
---------------------------------------
  All blocks    : name
  agent         : endpoint_url, model_name, system_prompt,
                  context_policy (dropdown), context_n (spin, conditional)
  user_input    : user_text (multi-line)
  splitter      : output node count (+ / − buttons)
  combine       : input node count (+ / − buttons)
"""

from __future__ import annotations
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QTextEdit, QSpinBox,
    QComboBox, QPushButton, QFrame, QSizePolicy, QCheckBox,
    QScrollArea,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from harness_core.blocks.base_block import BaseBlock


class BlockEditorPanel(QWidget):
    """
    Dynamically generated property editor for the selected block.

    load_block(block, scene) populates the form.
    clear() resets to the empty placeholder state.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._block: BaseBlock | None = None
        self._scene = None
        self._setup_shell()

    # ------------------------------------------------------------------
    # Shell layout (permanent wrapper)
    # ------------------------------------------------------------------

    def _setup_shell(self) -> None:
        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 0, 0, 0)
        self._outer_layout.setSpacing(0)

        self._inner = QWidget()
        self._inner.setStyleSheet("background: #1e1e2e;")
        self._inner_layout = QVBoxLayout(self._inner)
        self._inner_layout.setContentsMargins(10, 10, 10, 10)
        self._inner_layout.setSpacing(8)
        self._outer_layout.addWidget(self._inner)

        # Default placeholder
        lbl = QLabel("Select a block\nto edit its properties.")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #555566; font-size: 9pt;")
        self._inner_layout.addWidget(lbl)
        self._inner_layout.addStretch()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_block(self, block: BaseBlock, scene=None) -> None:
        """Populate the form from block."""
        self._block = block
        self._scene = scene
        self._rebuild()

    def clear(self) -> None:
        """Reset to the empty placeholder state."""
        self._block = None
        self._scene = None
        self._clear_inner()
        lbl = QLabel("Select a block\nto edit its properties.")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #555566; font-size: 9pt;")
        self._inner_layout.addWidget(lbl)
        self._inner_layout.addStretch()

    # ------------------------------------------------------------------
    # Form construction
    # ------------------------------------------------------------------

    def _rebuild(self) -> None:
        self._clear_inner()
        b = self._block
        if b is None:
            return

        # ── Header ────────────────────────────────────────────────────
        header = QLabel(b.BLOCK_TYPE.upper())
        header.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        header.setStyleSheet("color: #666677; letter-spacing: 1px;")
        self._inner_layout.addWidget(header)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #333344;")
        self._inner_layout.addWidget(sep)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setSpacing(6)
        self._inner_layout.addLayout(form)

        # ── Name (all block types) ─────────────────────────────────
        name_edit = self._line_edit(b.name)
        name_edit.textChanged.connect(lambda v: setattr(b, "name", v))
        form.addRow(self._label("Name"), name_edit)

        # ── Type-specific fields ───────────────────────────────────
        if b.BLOCK_TYPE == "agent":
            self._agent_fields(b, form)
        elif b.BLOCK_TYPE == "user_input":
            self._user_input_fields(b, form)
        elif b.BLOCK_TYPE == "splitter":
            self._splitter_fields(b)
        elif b.BLOCK_TYPE == "combine":
            self._combine_fields(b)
        elif b.BLOCK_TYPE == "display":
            self._display_fields(b, form)
        elif b.BLOCK_TYPE == "start":
            self._info_label("Emits a trigger impulse when the pipeline starts.")
        elif b.BLOCK_TYPE == "pause":
            self._info_label("Halts pipeline execution.\nClick Resume in the Run panel to continue.")
        elif b.BLOCK_TYPE == "loop_controller":
            self._loop_controller_fields(b, form)
        elif b.BLOCK_TYPE == "decider":
            self._decider_fields(b, form)
        elif b.BLOCK_TYPE == "stop":
            self._info_label("Stops all pipeline activity immediately.")

        self._inner_layout.addStretch()
        self._add_execution_count(b)

    def _agent_fields(self, b, form: QFormLayout) -> None:
        url_edit = self._line_edit(b.endpoint_url)
        url_edit.textChanged.connect(lambda v: setattr(b, "endpoint_url", v))
        form.addRow(self._label("Endpoint URL"), url_edit)

        model_edit = self._line_edit(b.model_name)
        model_edit.textChanged.connect(lambda v: setattr(b, "model_name", v))
        form.addRow(self._label("Model"), model_edit)

        # System prompt — multi-line
        sp_label = self._label("System Prompt")
        sp_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        sp_edit = QTextEdit(b.system_prompt)
        sp_edit.setFixedHeight(90)
        sp_edit.setStyleSheet(self._input_style())
        sp_edit.textChanged.connect(lambda: setattr(b, "system_prompt", sp_edit.toPlainText()))
        form.addRow(sp_label, sp_edit)

        # Input message limit
        input_spin = QSpinBox()
        input_spin.setRange(0, 500)
        input_spin.setValue(b.input_n)
        input_spin.setSuffix(" msgs")
        input_spin.setSpecialValueText("all")
        input_spin.setToolTip("Messages sent to the LLM (0 = all)")
        input_spin.setStyleSheet(self._input_style())
        input_spin.valueChanged.connect(lambda v: setattr(b, "input_n", v))
        form.addRow(self._label("Input Limit"), input_spin)

        # Output message limit
        output_spin = QSpinBox()
        output_spin.setRange(0, 500)
        output_spin.setValue(b.output_n)
        output_spin.setSuffix(" msgs")
        output_spin.setSpecialValueText("all")
        output_spin.setToolTip("Messages emitted downstream (0 = all)")
        output_spin.setStyleSheet(self._input_style())
        output_spin.valueChanged.connect(lambda v: setattr(b, "output_n", v))
        form.addRow(self._label("Output Limit"), output_spin)

        self._agent_tool_fields(b)

    def _agent_tool_fields(self, b) -> None:
        """Tool checklist + permission overrides + max-iterations for an AgentBlock."""
        from harness_core.toolkit.tool_registry import tool_registry
        from harness_core.toolkit.permission import PermissionLevel

        _PERM_LABELS = [
            ("Default",      None),
            ("Always Allow", PermissionLevel.ALWAYS_ALLOW),
            ("Ask Each Time", PermissionLevel.ASK_EACH_TIME),
            ("Always Deny",  PermissionLevel.ALWAYS_DENY),
        ]

        # ── Section header ────────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #333344;")
        self._inner_layout.addWidget(sep)

        hdr = QLabel("TOOLS")
        hdr.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        hdr.setStyleSheet("color: #666677; letter-spacing: 1px;")
        self._inner_layout.addWidget(hdr)

        all_tools = tool_registry.all_tools()
        if not all_tools:
            self._info_label("No tools registered.")
        else:
            # Scroll area so the list doesn't overflow on small panels
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFixedHeight(min(32 * len(all_tools) + 8, 180))
            scroll.setStyleSheet(
                "QScrollArea { background: #252535; border: 1px solid #333344; border-radius: 3px; }"
                "QScrollBar:vertical { width: 8px; background: #1e1e2e; }"
                "QScrollBar::handle:vertical { background: #44445a; border-radius: 3px; }"
            )
            container = QWidget()
            container.setStyleSheet("background: #252535;")
            vbox = QVBoxLayout(container)
            vbox.setContentsMargins(4, 4, 4, 4)
            vbox.setSpacing(2)

            for tool in all_tools:
                row_w = QWidget()
                row_w.setStyleSheet("background: transparent;")
                row = QHBoxLayout(row_w)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)

                chk = QCheckBox(tool.name)
                chk.setChecked(tool.name in b.enabled_tools)
                chk.setStyleSheet("color: #ddddee; font-size: 9pt; background: transparent;")
                row.addWidget(chk)
                row.addStretch()

                perm_box = QComboBox()
                perm_box.setFixedWidth(110)
                for label, _ in _PERM_LABELS:
                    perm_box.addItem(label)
                # Set current index based on tool's override
                current_override = tool.permission_override
                current_idx = 0
                for idx, (_, lvl) in enumerate(_PERM_LABELS):
                    if lvl == current_override:
                        current_idx = idx
                        break
                perm_box.setCurrentIndex(current_idx)
                perm_box.setStyleSheet(self._input_style())
                perm_box.setEnabled(tool.name in b.enabled_tools)
                row.addWidget(perm_box)

                def _make_handlers(t, cb, pb, labels):
                    def on_check(checked, _t=t, _cb=cb, _pb=pb):
                        if checked:
                            if _t.name not in b.enabled_tools:
                                b.enabled_tools.append(_t.name)
                        else:
                            b.enabled_tools = [x for x in b.enabled_tools if x != _t.name]
                        _pb.setEnabled(checked)

                    def on_perm(idx, _t=t, _labels=labels):
                        _t.permission_override = _labels[idx][1]

                    return on_check, on_perm

                on_check, on_perm = _make_handlers(tool, chk, perm_box, _PERM_LABELS)
                chk.toggled.connect(on_check)
                perm_box.currentIndexChanged.connect(on_perm)

                vbox.addWidget(row_w)

            scroll.setWidget(container)
            self._inner_layout.addWidget(scroll)

        # ── Max iterations ────────────────────────────────────────────
        iter_form = QFormLayout()
        iter_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        iter_form.setSpacing(6)

        iter_spin = QSpinBox()
        iter_spin.setRange(1, 100)
        iter_spin.setValue(b.tool_max_iterations)
        iter_spin.setSuffix(" rounds")
        iter_spin.setToolTip("Maximum tool-call rounds before raising an error")
        iter_spin.setStyleSheet(self._input_style())
        iter_spin.valueChanged.connect(lambda v: setattr(b, "tool_max_iterations", v))
        iter_form.addRow(self._label("Max Iterations"), iter_spin)

        self._inner_layout.addLayout(iter_form)

    def _user_input_fields(self, b, form: QFormLayout) -> None:
        ut_label = self._label("User Text")
        ut_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        ut_edit = QTextEdit(b.user_text)
        ut_edit.setFixedHeight(100)
        ut_edit.setStyleSheet(self._input_style())
        ut_edit.textChanged.connect(lambda: setattr(b, "user_text", ut_edit.toPlainText()))
        form.addRow(ut_label, ut_edit)

        chk = QCheckBox("Remember message")
        chk.setChecked(b.remember_message)
        chk.setStyleSheet("color: #ddddee; font-size: 9pt;")
        chk.setToolTip(
            "When checked, the entered text is reused on every run.\n"
            "When unchecked, the text is cleared after each run and\n"
            "a new message is requested."
        )
        chk.toggled.connect(lambda v: setattr(b, "remember_message", v))
        form.addRow(self._label(""), chk)

    def _splitter_fields(self, b) -> None:
        self._node_count_widget(
            label="Output nodes",
            count=len(b.output_nodes),
            on_add=lambda: self._splitter_add(b),
            on_remove=lambda: self._splitter_remove(b),
        )

    def _loop_controller_fields(self, b, form: QFormLayout) -> None:
        spin = QSpinBox()
        spin.setRange(1, 10000)
        spin.setValue(b.max_iterations)
        spin.setSuffix(" times")
        spin.setToolTip("Maximum number of loop iterations before exiting via the 'exit' output")
        spin.setStyleSheet(self._input_style())
        spin.valueChanged.connect(lambda v: setattr(b, "max_iterations", v))
        form.addRow(self._label("Max Iterations"), spin)

    def _decider_fields(self, b, form: QFormLayout) -> None:
        url_edit = self._line_edit(b.endpoint_url)
        url_edit.textChanged.connect(lambda v: setattr(b, "endpoint_url", v))
        form.addRow(self._label("Endpoint URL"), url_edit)

        model_edit = self._line_edit(b.model_name)
        model_edit.textChanged.connect(lambda v: setattr(b, "model_name", v))
        form.addRow(self._label("Model"), model_edit)

        sp_label = self._label("System Prompt")
        sp_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        sp_edit = QTextEdit(b.system_prompt)
        sp_edit.setFixedHeight(80)
        sp_edit.setStyleSheet(self._input_style())
        sp_edit.textChanged.connect(lambda: setattr(b, "system_prompt", sp_edit.toPlainText()))
        form.addRow(sp_label, sp_edit)

        dp_label = self._label("Decision Prompt")
        dp_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        dp_edit = QTextEdit(b.decision_prompt)
        dp_edit.setFixedHeight(70)
        dp_edit.setStyleSheet(self._input_style())
        dp_edit.setToolTip(
            "Appended as the final user message.\n"
            "Must instruct the model to reply with PATH_A or PATH_B."
        )
        dp_edit.textChanged.connect(lambda: setattr(b, "decision_prompt", dp_edit.toPlainText()))
        form.addRow(dp_label, dp_edit)

        input_spin = QSpinBox()
        input_spin.setRange(0, 500)
        input_spin.setValue(b.input_n)
        input_spin.setSuffix(" msgs")
        input_spin.setSpecialValueText("all")
        input_spin.setToolTip("Messages sent to the LLM for context (0 = all)")
        input_spin.setStyleSheet(self._input_style())
        input_spin.valueChanged.connect(lambda v: setattr(b, "input_n", v))
        form.addRow(self._label("Input Limit"), input_spin)

        self._agent_tool_fields(b)

    def _display_fields(self, b, form: QFormLayout) -> None:
        chk = QCheckBox("Show full JSON")
        chk.setChecked(b.show_full_json)
        chk.setStyleSheet("color: #ddddee; font-size: 9pt;")
        chk.toggled.connect(lambda v: setattr(b, "show_full_json", v))
        form.addRow(self._label("Output"), chk)

        persist_chk = QCheckBox("Record history")
        persist_chk.setChecked(b.persist_history)
        persist_chk.setStyleSheet("color: #ddddee; font-size: 9pt;")
        persist_chk.setToolTip("Accumulate received batches for history browsing")
        persist_chk.toggled.connect(lambda v: setattr(b, "persist_history", v))
        form.addRow(self._label("History"), persist_chk)

        size_spin = QSpinBox()
        size_spin.setRange(1, 500)
        size_spin.setValue(b.max_history_size)
        size_spin.setSuffix(" batches")
        size_spin.setToolTip("Maximum number of batches to retain (oldest removed first)")
        size_spin.setStyleSheet(self._input_style())
        size_spin.valueChanged.connect(lambda v: b.set_max_history_size(v))
        form.addRow(self._label("Max Size"), size_spin)

        # History count + clear button on the same row
        count_row = QHBoxLayout()
        self._history_count_lbl = QLabel(f"{b.get_history_size()} recorded")
        self._history_count_lbl.setStyleSheet("color: #666677; font-size: 8pt;")
        count_row.addWidget(self._history_count_lbl)
        count_row.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.setFixedSize(52, 22)
        clear_btn.setStyleSheet("""
            QPushButton {
                background: #2a2a3e; color: #ccccdd;
                border: 1px solid #44445a; border-radius: 3px;
                font-size: 8pt;
            }
            QPushButton:hover { background: #33334e; }
        """)

        def _clear_history():
            b.clear_message_history()
            self._history_count_lbl.setText("0 recorded")

        clear_btn.clicked.connect(_clear_history)
        count_row.addWidget(clear_btn)
        form.addRow(self._label("Batches"), count_row)

    def _combine_fields(self, b) -> None:
        self._node_count_widget(
            label="Input nodes",
            count=len(b.input_nodes),
            on_add=lambda: self._combine_add(b),
            on_remove=lambda: self._combine_remove(b),
        )

    def _node_count_widget(self, label, count, on_add, on_remove) -> None:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet("color: #888899; font-size: 9pt;")
        self._count_label = QLabel(str(count))
        self._count_label.setStyleSheet("color: #ccccdd; font-size: 9pt; min-width: 20px;")
        self._count_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_plus = QPushButton("+")
        btn_minus = QPushButton("−")
        for btn in (btn_plus, btn_minus):
            btn.setFixedSize(24, 24)
            btn.setStyleSheet("""
                QPushButton { background: #2a2a3e; color: #ccccdd;
                              border: 1px solid #44445a; border-radius: 3px; }
                QPushButton:hover { background: #33334e; }
            """)

        def do_add():
            on_add()
            n = len(self._block.output_nodes if self._block.BLOCK_TYPE == "splitter"
                    else self._block.input_nodes)
            self._count_label.setText(str(n))

        def do_remove():
            on_remove()
            n = len(self._block.output_nodes if self._block.BLOCK_TYPE == "splitter"
                    else self._block.input_nodes)
            self._count_label.setText(str(n))

        btn_plus.clicked.connect(do_add)
        btn_minus.clicked.connect(do_remove)

        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(btn_minus)
        row.addWidget(self._count_label)
        row.addWidget(btn_plus)
        self._inner_layout.addLayout(row)

    def _splitter_add(self, b) -> None:
        new_node = b.add_output()
        if self._scene:
            item = self._scene._block_items.get(b.block_id)
            if item:
                item.add_node_item(new_node)

    def _splitter_remove(self, b) -> None:
        if len(b.output_nodes) > 1:
            last_id = b.output_nodes[-1].node_id
            item = None
            if self._scene:
                self._scene.remove_pipes_for_node(b.block_id, last_id)
                item = self._scene._block_items.get(b.block_id)
            b.remove_output(last_id)
            if item:
                item.remove_node_item(last_id)

    def _combine_add(self, b) -> None:
        new_node = b.add_input()
        if self._scene:
            item = self._scene._block_items.get(b.block_id)
            if item:
                item.add_node_item(new_node)

    def _combine_remove(self, b) -> None:
        if len(b.input_nodes) > 1:
            last_id = b.input_nodes[-1].node_id
            item = None
            if self._scene:
                self._scene.remove_pipes_for_node(b.block_id, last_id)
                item = self._scene._block_items.get(b.block_id)
            b.remove_input(last_id)
            if item:
                item.remove_node_item(last_id)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _clear_inner(self) -> None:
        old = self._inner
        self._inner = QWidget()
        self._inner.setStyleSheet("background: #1e1e2e;")
        self._inner_layout = QVBoxLayout(self._inner)
        self._inner_layout.setContentsMargins(10, 10, 10, 10)
        self._inner_layout.setSpacing(8)
        self._outer_layout.replaceWidget(old, self._inner)
        old.deleteLater()

    def _add_execution_count(self, b: BaseBlock) -> None:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #333344;")
        self._inner_layout.addWidget(sep)

        count = getattr(b, "execution_count", 0)
        lbl = QLabel(f"Times run: {count}")
        lbl.setStyleSheet(
            "color: #555566; font-size: 8pt; padding: 4px 0px;"
        )
        self._inner_layout.addWidget(lbl)

    def _info_label(self, text: str) -> None:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            "color: #666677; font-size: 8pt; padding: 4px;"
            "background: #252535; border-radius: 3px;"
        )
        self._inner_layout.addWidget(lbl)

    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #888899; font-size: 9pt;")
        return lbl

    def _line_edit(self, text: str = "") -> QLineEdit:
        w = QLineEdit(text)
        w.setStyleSheet(self._input_style())
        return w

    def _input_style(self) -> str:
        return """
            QLineEdit, QTextEdit, QSpinBox, QComboBox {
                background: #2a2a3e;
                color: #ddddee;
                border: 1px solid #44445a;
                border-radius: 3px;
                padding: 3px 6px;
                font-size: 9pt;
            }
            QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {
                border: 1px solid #6666aa;
            }
            QComboBox::drop-down { border: none; }
            QComboBox QAbstractItemView {
                background: #2a2a3e; color: #ddddee;
                selection-background-color: #44449a;
            }
        """
