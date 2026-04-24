"""
core/blocks/agent_block.py — An LLM-powered agent block.

Sends a message list to an LM Studio (OpenAI-compatible) endpoint and
appends the assistant's reply as a new Message.

Configuration fields (all editable in the UI)
----------------------------------------------
endpoint_url  : LM Studio server URL  e.g. "http://localhost:1234/v1"
model_name    : model string shown in LM Studio
system_prompt : injected as the first system message every call
input_n       : number of messages from the tail of the input list sent to
                the LLM; 0 means send all
output_n      : number of messages from the tail of the result list emitted
                downstream; 0 means emit all
"""

from __future__ import annotations
from harness_core.message import Message, make_message, make_node, messages_to_api
from .base_block import BaseBlock


class AgentBlock(BaseBlock):
    BLOCK_TYPE = "agent"

    def __init__(self, name: str = "Agent", block_id: str | None = None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes = [make_node("messages in", "input")]
        self.output_nodes = [make_node("messages out", "output")]

        # LM Studio connection
        self.endpoint_url: str = "http://localhost:1234/v1"
        self.model_name: str = "local-model"

        # Agent identity
        self.system_prompt: str = "You are a helpful assistant."

        # Message limits (0 = no limit)
        self.input_n: int = 0
        self.output_n: int = 0

    # ------------------------------------------------------------------
    # Message trimming
    # ------------------------------------------------------------------

    def _trim_input(self, messages: list[Message]) -> list[Message]:
        """Return the tail of messages that the LLM will receive."""
        return messages[-self.input_n:] if self.input_n > 0 else messages

    def _trim_output(self, messages: list[Message]) -> list[Message]:
        """Return the tail of messages that will be emitted downstream."""
        return messages[-self.output_n:] if self.output_n > 0 else messages

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(self, inputs: dict[str, list[Message]]) -> dict[str, list[Message]]:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "The 'openai' package is required for AgentBlock. "
                "Install it with: pip install openai"
            ) from exc

        raw_messages: list[Message] = inputs.get(self.input_nodes[0].node_id, [])
        context = [m for m in self._trim_input(raw_messages) if "trigger" not in m.tags]

        # Build the API payload
        api_messages = [{"role": "system", "content": self.system_prompt}]
        api_messages.extend(messages_to_api(context))

        # Ensure the URL includes the /v1 path that LM-Studio-compatible
        # servers expect. Users often omit it (e.g. "http://127.0.0.1:1234").
        base_url = self.endpoint_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"

        client = OpenAI(base_url=base_url, api_key="lm-studio")
        response = client.chat.completions.create(
            model=self.model_name,
            messages=api_messages,
        )

        reply_text = response.choices[0].message.content or ""
        reply = make_message(
            role="assistant",
            content=reply_text,
            source_block=self.block_id,
        )

        result = raw_messages + [reply]
        return {self.output_nodes[0].node_id: self._trim_output(result)}

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {
            "endpoint_url": self.endpoint_url,
            "model_name": self.model_name,
            "system_prompt": self.system_prompt,
            "input_n": self.input_n,
            "output_n": self.output_n,
        }

    def _extra_from_dict(self, data: dict) -> None:
        self.endpoint_url = data.get("endpoint_url", "http://localhost:1234/v1")
        self.model_name = data.get("model_name", "local-model")
        self.system_prompt = data.get("system_prompt", "You are a helpful assistant.")
        # Migrate legacy context_policy/context_n fields
        legacy_n = data.get("context_n", 0)
        legacy_policy = data.get("context_policy", "all")
        self.input_n = data.get("input_n", legacy_n if legacy_policy == "last_n" else 0)
        self.output_n = data.get("output_n", 0)
