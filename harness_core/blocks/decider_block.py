"""
core/blocks/decider_block.py — An LLM-powered routing block.

Sends the incoming messages (plus a decision prompt) to an LM Studio endpoint,
interprets the response as PATH_A or PATH_B, and forwards the full upstream
message list to exactly one of two output nodes.  The unchosen output receives
an empty list, which triggers the runner's dead-branch skip so downstream
blocks on that path are not executed.

Configuration fields (all editable in the UI)
----------------------------------------------
endpoint_url        : LM Studio server URL  e.g. "http://localhost:1234/v1"
model_name          : model string shown in LM Studio
system_prompt       : injected as the first system message every call
decision_prompt     : appended as a final user message; must elicit PATH_A or
                      PATH_B in the response (case-insensitive)
input_n             : number of messages from the tail of the input list sent to
                      the LLM for context; 0 means send all.  The full upstream
                      list is always forwarded downstream regardless.
enabled_tools       : list of tool names the agent may call while reasoning
                      before returning a routing decision
tool_max_iterations : maximum tool-call rounds before raising an error
"""

from __future__ import annotations
from harness_core.message import Message, make_node, messages_to_api
from .base_block import BaseBlock


_DEFAULT_SYSTEM = (
    "You are a decision-making agent. Analyse the conversation and decide "
    "which path to take. Respond with exactly PATH_A or PATH_B — nothing else."
)
_DEFAULT_DECISION = (
    "Based on the conversation above, which path should be taken? "
    "Respond with PATH_A or PATH_B only."
)


class DeciderBlock(BaseBlock):
    BLOCK_TYPE = "decider"

    def __init__(self, name: str = "Decider", block_id: str | None = None):
        super().__init__(name=name, block_id=block_id)
        self.input_nodes  = [make_node("messages in", "input")]
        self.output_nodes = [
            make_node("path A", "output"),
            make_node("path B", "output"),
        ]

        # LM Studio connection
        self.endpoint_url: str = "http://localhost:1234/v1"
        self.model_name: str   = "local-model"

        # Agent identity and routing instruction
        self.system_prompt:   str = _DEFAULT_SYSTEM
        self.decision_prompt: str = _DEFAULT_DECISION

        # How many tail messages to send to the LLM for context (0 = all)
        self.input_n: int = 0

        # Tool calling — same infrastructure as AgentBlock
        self.enabled_tools: list[str] = []
        self.tool_max_iterations: int = 10

        # Injected by PipelineRunner before run() when enabled_tools is non-empty.
        # Signature: (block_id, tool_name, description, details) -> bool
        self._on_permission_required = None

        from harness_core.toolkit.tool_registry import tool_registry
        self._tool_registry = tool_registry

        # Set by run() so the runner can inspect which node was chosen.
        self._last_chosen_node_id: str | None = None

    # ------------------------------------------------------------------
    # Message trimming
    # ------------------------------------------------------------------

    def _trim_input(self, messages: list[Message]) -> list[Message]:
        return messages[-self.input_n:] if self.input_n > 0 else messages

    # ------------------------------------------------------------------
    # Tool helpers (mirrors AgentBlock exactly)
    # ------------------------------------------------------------------

    def _build_tools_payload(self) -> list[dict]:
        return self._tool_registry.openai_schemas(self.enabled_tools)

    def _validate_tool_args(self, tool, args: dict) -> None:
        missing = [k for k in tool.parameters_schema if k not in args]
        if missing:
            raise ValueError(
                f"Tool '{tool.name}' missing required argument(s): {missing}"
            )

    def _dispatch_tool_call(self, tool_call: dict) -> Message:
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

        tool = self._tool_registry.get(name)
        if tool is None:
            return _error(f"Error: unknown tool '{name}'.")

        try:
            args = json.loads(tool_call["function"]["arguments"])
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            return _error(f"Error: could not parse arguments for '{name}': {exc}")

        try:
            self._validate_tool_args(tool, args)
        except ValueError as exc:
            return _error(str(exc))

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
                "The 'openai' package is required for DeciderBlock. "
                "Install it with: pip install openai"
            ) from exc

        raw_messages: list[Message] = inputs.get(self.input_nodes[0].node_id, [])

        # Only the trimmed slice is sent to the LLM for context; the full
        # raw list is always forwarded downstream on the chosen path.
        context = [m for m in self._trim_input(raw_messages) if "trigger" not in m.tags]

        base_url = self.endpoint_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"

        client        = OpenAI(base_url=base_url, api_key="lm-studio")
        tools_payload = self._build_tools_payload() if self.enabled_tools else None

        # api_context grows with tool call/result pairs across iterations.
        # These are used only for the routing decision; tool messages are
        # NOT forwarded to downstream blocks.
        api_context: list[Message] = list(context)
        iteration   = 0
        decision_text = ""

        while True:
            if iteration > self.tool_max_iterations:
                raise RuntimeError(
                    f"Decider tool loop exceeded {self.tool_max_iterations} "
                    "iterations without a routing decision"
                )

            api_messages = [{"role": "system", "content": self.system_prompt}]
            api_messages.extend(messages_to_api(api_context))
            api_messages.append({"role": "user", "content": self.decision_prompt})

            kwargs: dict = {"model": self.model_name, "messages": api_messages}
            if tools_payload:
                kwargs["tools"] = tools_payload

            response = client.chat.completions.create(**kwargs)
            choice   = response.choices[0].message

            tool_calls = getattr(choice, "tool_calls", None)
            if tool_calls:
                # Accumulate tool call/result pairs in api_context so the LLM
                # can use the results in the next iteration.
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

                iteration += 1
            else:
                decision_text = (getattr(choice, "content", "") or "").lower()
                break

        # Parse decision. PATH_A takes priority when both strings appear.
        # Defaults to PATH_A when neither appears (ambiguous response).
        if "path_b" in decision_text and "path_a" not in decision_text:
            use_path_a = False
        else:
            use_path_a = True

        chosen_idx   = 0 if use_path_a else 1
        unchosen_idx = 1 - chosen_idx

        chosen_node_id   = self.output_nodes[chosen_idx].node_id
        unchosen_node_id = self.output_nodes[unchosen_idx].node_id

        self._last_chosen_node_id = chosen_node_id

        return {
            chosen_node_id:   raw_messages,  # full upstream list forwarded as-is
            unchosen_node_id: [],             # empty → runner skips unchosen branch
        }

    # ------------------------------------------------------------------
    # Serialisation extras
    # ------------------------------------------------------------------

    def _extra_to_dict(self) -> dict:
        return {
            "endpoint_url":        self.endpoint_url,
            "model_name":          self.model_name,
            "system_prompt":       self.system_prompt,
            "decision_prompt":     self.decision_prompt,
            "input_n":             self.input_n,
            "enabled_tools":       self.enabled_tools,
            "tool_max_iterations": self.tool_max_iterations,
        }

    def _extra_from_dict(self, data: dict) -> None:
        self.endpoint_url        = data.get("endpoint_url",        "http://localhost:1234/v1")
        self.model_name          = data.get("model_name",          "local-model")
        self.system_prompt       = data.get("system_prompt",       _DEFAULT_SYSTEM)
        self.decision_prompt     = data.get("decision_prompt",     _DEFAULT_DECISION)
        self.input_n             = data.get("input_n",             0)
        self.enabled_tools       = data.get("enabled_tools",       [])
        self.tool_max_iterations = data.get("tool_max_iterations", 10)
