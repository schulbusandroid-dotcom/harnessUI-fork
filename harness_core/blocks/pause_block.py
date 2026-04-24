from __future__ import annotations
from typing import Any

from harness_core.blocks.base_block import BaseBlock
from harness_core.message import Message, make_node


class PauseBlock(BaseBlock):
    """
    Halts pipeline execution and waits for the user to click Resume.
    Input messages are passed through unchanged once execution resumes.
    The actual pause/resume coordination is handled by PipelineRunner
    via its on_pause callback.
    """

    BLOCK_TYPE = "pause"

    def __init__(self, name: str = "", block_id: str | None = None):
        super().__init__(name=name or "Pause", block_id=block_id)
        self.input_nodes  = [make_node("in", "input")]
        self.output_nodes = [make_node("out", "output")]

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        messages: list[Message] = []
        for msg_list in inputs.values():
            messages.extend(msg_list)
        return {self.output_nodes[0].node_id: messages}

    def _extra_to_dict(self) -> dict[str, Any]:
        return {}

    def _extra_from_dict(self, data: dict[str, Any]) -> None:
        pass
