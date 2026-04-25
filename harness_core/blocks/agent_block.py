"""
core/blocks/agent_block.py — An LLM-powered agent block.

Sends a message list to an LM Studio (OpenAI-compatible) endpoint and
appends the assistant's reply as a new Message.

Configuration fields (all editable in the UI)
----------------------------------------------
endpoint_url       : LM Studio server URL  e.g. "http://localhost:1234/v1"
model_name         : model string shown in LM Studio
system_prompt      : injected as the first system message every call
input_n            : number of messages from the tail of the input list sent to
                     the LLM; 0 means send all
output_n           : number of messages from the tail of the result list emitted
                     downstream; 0 means emit all
enabled_tools      : list of tool names (from the toolkit registry) this agent
                     may call; empty list disables tool calling entirely
tool_max_iterations: maximum number of tool-call rounds before raising an error
"""

from __future__ import annotations
from harness_core.message import Message, make_message, make_node, messages_to_api
from .base_block import BaseBlock


class AgentBlock(BaseBlock):
    BLOCK_TYPE = "agent"

    def __init__(self, name: str = "Agent", block_id: str | None = None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("messages in",  "input")]
        self.output_nodes = [make_node("messages out", "output")]

        # LM Studio connection
        self.endpoint_url: str = "http://localhost:1234/v1"
        self.model_name: str   = "local-model"

        # Agent identity
        self.system_prompt: str = "You are a helpful assistant."

        # Message limits (0 = no limit)
        self.input_n:  int = 0
        self.output_n: int = 0

        # Tool calling
        self.enabled_tools: list[str]  = []
        self.tool_max_iterations: int  = 10

        # Injected by PipelineRunner before run() when enabled_tools is non-empty.
        # Signature: (block_id, tool_name, description, details) -> bool
        self._on_permission_required = None

        # Allows tests to inject a fresh ToolRegistry without touching the singleton.
        from harness_core.toolkit.tool_registry import tool_registry
        self._tool_registry = tool_registry

    # ------------------------------------------------------------------
    # Message trimming
    # ------------------------------------------------------------------

    def _trim_input(self, messages: list[Message]) -> list[Message]:
        return messages[-self.input_n:] if self.input_n > 0 else messages

    def _trim_output(self, messages: list[Message]) -> list[Message]:
        return messages[-self.output_n:] if self.output_n > 0 else messages

    # ------------------------------------------------------------------
    # Tool helpers
    # ------------------------------------------------------------------

    def _build_tools_payload(self) -> list[dict]:
        """Return the OpenAI tool schema list for all enabled tools."""
        return self._tool_registry.openai_schemas(self.enabled_tools)

    def _validate_tool_args(self, tool, args: dict) -> None:
        """Raise ValueError if any required parameter is missing from args."""
        missing = [k for k in tool.parameters_schema if k not in args]
        if missing:
            raise ValueError(
                f"Tool '{tool.name}' missing required argument(s): {missing}"
            )

    def _dispatch_tool_call(self, tool_call: dict) -> Message:
        """
        Resolve, permission-check, and execute one tool call from the LLM.
        Always returns a role='tool' Message — errors are reported as content
        so the LLM can see them and decide how to proceed.
        """
        import json
        from harness_core.toolkit.permission import PermissionLevel

        name    = tool_call["function"]["name"]
        call_id = tool_call["id"]

        def _error(msg: str) -> Message:
            return Message(
                role="tool",
                content=msg,
                tool_call_id=call_id,
                source_block=self.block_id,
            )

        # Unknown tool
        tool = self._tool_registry.get(name)
        if tool is None:
            return _error(f"Error: unknown tool '{name}'.")

        # Parse arguments
        try:
            args = json.loads(tool_call["function"]["arguments"])
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            return _error(f"Error: could not parse arguments for '{name}': {exc}")

        # Validate required arguments
        try:
            self._validate_tool_args(tool, args)
        except ValueError as exc:
            return _error(str(exc))

        # Permission check
        level = tool.effective_permission
        if level == PermissionLevel.ALWAYS_DENY:
            return _error(f"Error: tool '{name}' is not permitted.")

        if level == PermissionLevel.ASK_EACH_TIME:
            cb = self._on_permission_required
            allowed = (
                cb(self.block_id, name, tool.description, tool.permission_detail(args))
                if cb is not None
                else False
            )
            if not allowed:
                return _error(f"Error: permission denied for tool '{name}'.")

        # Execute
        try:
            result = tool.run(args)
        except Exception as exc:
            return _error(
                f"Error: tool '{name}' raised {type(exc).__name__}: {exc}"
            )

        return Message(
            role="tool",
            content=result.error if result.is_error else result.content,
            tool_call_id=call_id,
            source_block=self.block_id,
        )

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
        initial_context = [
            m for m in self._trim_input(raw_messages) if "trigger" not in m.tags
        ]

        base_url = self.endpoint_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"

        client       = OpenAI(base_url=base_url, api_key="lm-studio")
        tools_payload = self._build_tools_payload() if self.enabled_tools else None

        # api_context grows with tool call/result pairs across iterations.
        # new_messages collects everything generated this run (for output).
        api_context:  list[Message] = list(initial_context)
        new_messages: list[Message] = []
        iteration = 0

        while True:
            if iteration > self.tool_max_iterations:
                raise RuntimeError(
                    f"Tool loop exceeded {self.tool_max_iterations} iterations "
                    f"without a final text response"
                )

            api_messages = [{"role": "system", "content": self.system_prompt}]
            api_messages.extend(messages_to_api(api_context))

            kwargs: dict = {"model": self.model_name, "messages": api_messages}
            if tools_payload:
                kwargs["tools"] = tools_payload

            response = client.chat.completions.create(**kwargs)
            choice   = response.choices[0].message

            tool_calls = getattr(choice, "tool_calls", None)
            if tool_calls:
                assistant_msg = Message(
                    role="assistant",
                    content=getattr(choice, "content", "") or "",
                    source_block=self.block_id,
                    tool_calls=[
                        {
                            "id": tc.id,
                            "type": tc.type,
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in tool_calls
                    ],
                )
                api_context.append(assistant_msg)
                new_messages.append(assistant_msg)

                for tc in tool_calls:
                    result_msg = self._dispatch_tool_call({
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    })
                    api_context.append(result_msg)
                    new_messages.append(result_msg)

                iteration += 1
            else:
                reply = make_message(
                    role="assistant",
                    content=getattr(choice, "content", "") or "",
                    source_block=self.block_id,
                )
                new_messages.append(reply)
                break

        result = raw_messages + new_messages
        return {self.output_nodes[0].node_id: self._trim_output(result)}

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {
            "endpoint_url":        self.endpoint_url,
            "model_name":          self.model_name,
            "system_prompt":       self.system_prompt,
            "input_n":             self.input_n,
            "output_n":            self.output_n,
            "enabled_tools":       self.enabled_tools,
            "tool_max_iterations": self.tool_max_iterations,
        }

    def _extra_from_dict(self, data: dict) -> None:
        self.endpoint_url  = data.get("endpoint_url",  "http://localhost:1234/v1")
        self.model_name    = data.get("model_name",    "local-model")
        self.system_prompt = data.get("system_prompt", "You are a helpful assistant.")
        # Migrate legacy context_policy/context_n fields
        legacy_n      = data.get("context_n", 0)
        legacy_policy = data.get("context_policy", "all")
        self.input_n   = data.get("input_n",  legacy_n if legacy_policy == "last_n" else 0)
        self.output_n  = data.get("output_n", 0)
        self.enabled_tools       = data.get("enabled_tools",       [])
        self.tool_max_iterations = data.get("tool_max_iterations", 10)
