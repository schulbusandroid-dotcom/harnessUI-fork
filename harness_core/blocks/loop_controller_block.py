"""
core/blocks/loop_controller_block.py — Controls iterative loops in a pipeline.

A LoopControllerBlock must be present in every cycle. It tracks how many
times the loop has run and decides whether to continue looping ("loop body"
output) or exit the loop ("exit" output).

Every valid cycle must contain exactly one LoopControllerBlock. The runner
uses it as the anchor to detect loop boundaries and manage iteration state.

Configuration
-------------
max_iterations : hard cap on the number of loop iterations (default 10)

Runtime state
-------------
current_iteration : incremented on each call to run(); reset to 0 before
                    each pipeline run. Not serialised.

Node layout
-----------
Input  : "loop in"   — receives messages each iteration (initial input on
                        first pass, feedback from loop body on subsequent passes)
Output : "loop body" — sends messages into the loop body (when continuing)
Output : "exit"      — sends messages downstream out of the loop (when done)
"""

from __future__ import annotations
from harness_core.message import make_node, Message
from harness_core.blocks.base_block import BaseBlock


class LoopControllerBlock(BaseBlock):
    BLOCK_TYPE = "loop_controller"

    def __init__(
        self,
        name: str = "Loop Controller",
        max_iterations: int = 10,
        block_id: str | None = None,
    ):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("loop in",   "input")]
        self.output_nodes = [
            make_node("loop body", "output"),
            make_node("exit",      "output"),
        ]
        self.max_iterations: int = max_iterations
        self.current_iteration: int = 0   # runtime only — not serialised

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        self.current_iteration += 1
        msgs = inputs.get(self.input_nodes[0].node_id, [])

        if self.current_iteration <= self.max_iterations:
            # Continue looping — send messages into the loop body
            return {self.output_nodes[0].node_id: msgs}
        else:
            # Max iterations reached — exit the loop
            return {self.output_nodes[1].node_id: msgs}

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {"max_iterations": self.max_iterations}

    def _extra_from_dict(self, data: dict) -> None:
        self.max_iterations = data.get("max_iterations", 10)
        self.current_iteration = 0   # always reset on load
