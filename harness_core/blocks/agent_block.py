"""
core/blocks/agent_block.py — An LLM-powered agent block.

Sends a message list to an LM Studio (OpenAI-compatible) endpoint and
appends the assistant's reply as a new Message.

Configuration fields (all editable in the UI)
----------------------------------------------
endpoint_url    : LM Studio server URL  e.g. "http://localhost:1234/v1"
model_name      : model string shown in LM Studio
system_prompt   : injected as the first system message every call
context_policy  : "all"    — send every message in the list
                  "last_n" — send only the most recent context_n messages
context_n       : number of messages kept when policy is "last_n"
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

        # Context window policy
        self.context_policy: str = "all"   # "all" | "last_n"
        self.context_n: int = 10

    # ------------------------------------------------------------------
    # Context trimming
    # ------------------------------------------------------------------

    def _apply_context_policy(self, messages: list[Message]) -> list[Message]:
        """Return the subset of messages to send based on the configured policy."""
        if self.context_policy == "last_n":
            return messages[-self.context_n:]
        return messages   # "all"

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
        context = self._apply_context_policy(raw_messages)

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

        # Pass original messages through plus the new reply
        return {self.output_nodes[0].node_id: raw_messages + [reply]}

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {
            "endpoint_url": self.endpoint_url,
            "model_name": self.model_name,
            "system_prompt": self.system_prompt,
            "context_policy": self.context_policy,
            "context_n": self.context_n,
        }

    def _extra_from_dict(self, data: dict) -> None:
        self.endpoint_url = data.get("endpoint_url", "http://localhost:1234/v1")
        self.model_name = data.get("model_name", "local-model")
        self.system_prompt = data.get("system_prompt", "You are a helpful assistant.")
        self.context_policy = data.get("context_policy", "all")
        self.context_n = data.get("context_n", 10)
