"""
core/message.py — Typed data models for Messages and Nodes.

This module is the single source of truth for the two most important
data structures in the system:

  Message  — one unit of content flowing through a pipe
  Node     — one connection point on a block (input or output)

Why dataclasses?
----------------
Using Python dataclasses instead of raw dicts gives us:
  - Autocompletion and type checking in any editor
  - A clear, documented contract for what fields exist
  - Controlled construction via __init__ (no silent typos in key names)
  - Easy conversion to/from plain dicts for JSON storage

Both classes implement to_dict() / from_dict() so the rest of the
system can serialise them without knowing their internals.
"""

from __future__ import annotations
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# Message
# ---------------------------------------------------------------------------

VALID_ROLES = {"user", "assistant", "system"}


@dataclass
class Message:
    """
    One unit of content travelling through a connector pipe.

    Fields
    ------
    role         : who produced this message — "user", "assistant", or "system"
    content      : the text payload
    source_block : block_id of the block that created this message
    timestamp    : UTC creation time (auto-set if not provided)
    tags         : optional list of string labels for filtering/routing (future use)
    message_id   : unique ID (auto-generated)

    Usage
    -----
    # Create
    msg = Message(role="user", content="Hello!", source_block="block-123")

    # Serialise
    d = msg.to_dict()

    # Deserialise
    msg2 = Message.from_dict(d)
    assert msg == msg2
    """

    role: str
    content: str
    source_block: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    tags: list[str] = field(default_factory=list)
    message_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        if self.role not in VALID_ROLES:
            raise ValueError(
                f"Invalid role {self.role!r}. Must be one of: {VALID_ROLES}"
            )
        if not isinstance(self.content, str):
            raise TypeError(f"Message.content must be a str, got {type(self.content)}")

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------

    def to_api_dict(self) -> dict[str, str]:
        """
        Return a minimal dict suitable for sending to an LLM API.
        Only includes 'role' and 'content' — no internal metadata.
        """
        return {"role": self.role, "content": self.content}

    def with_tag(self, tag: str) -> "Message":
        """Return a copy of this message with an additional tag."""
        import copy
        m = copy.deepcopy(self)
        if tag not in m.tags:
            m.tags.append(tag)
        return m

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "role": self.role,
            "content": self.content,
            "source_block": self.source_block,
            "timestamp": self.timestamp,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Message":
        return cls(
            role=data["role"],
            content=data["content"],
            source_block=data.get("source_block", ""),
            timestamp=data.get("timestamp", datetime.now(timezone.utc).isoformat()),
            tags=data.get("tags", []),
            message_id=data.get("message_id", str(uuid.uuid4())),
        )

    def __repr__(self) -> str:
        preview = self.content[:40].replace("\n", " ")
        return f"<Message [{self.role}] {preview!r} from={self.source_block[:8]}>"


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------

NODE_KINDS = {"input", "output"}


@dataclass
class Node:
    """
    One connection point on a block — either an input or an output.

    Nodes are what connector pipes attach to. Each block owns a list
    of input_nodes and a list of output_nodes.

    Fields
    ------
    label    : human-readable name shown in the UI (e.g. "messages in")
    kind     : "input" or "output"
    multi    : if True, this node can hold more than one pipe connection.
               Most nodes are single-connection; splitter outputs and
               combine inputs are multi=True.
    node_id  : unique ID (auto-generated)

    Usage
    -----
    n = Node(label="messages in", kind="input")
    d = n.to_dict()
    n2 = Node.from_dict(d)
    """

    label: str
    kind: str                           # "input" | "output"
    multi: bool = False
    node_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        if self.kind not in NODE_KINDS:
            raise ValueError(
                f"Invalid node kind {self.kind!r}. Must be one of: {NODE_KINDS}"
            )

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "label": self.label,
            "kind": self.kind,
            "multi": self.multi,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Node":
        return cls(
            label=data["label"],
            kind=data["kind"],
            multi=data.get("multi", False),
            node_id=data["node_id"],
        )

    def __repr__(self) -> str:
        return f"<Node [{self.kind}] {self.label!r} id={self.node_id[:8]}>"


# ---------------------------------------------------------------------------
# Helpers used throughout the codebase
# ---------------------------------------------------------------------------

def make_message(role: str, content: str, source_block: str = "") -> Message:
    """Convenience constructor — matches the old function signature."""
    return Message(role=role, content=content, source_block=source_block)


def make_node(label: str, kind: str, multi: bool = False) -> Node:
    """Convenience constructor — matches the old function signature."""
    return Node(label=label, kind=kind, multi=multi)


def messages_to_api(messages: list[Message]) -> list[dict[str, str]]:
    """Convert a list of Messages to the format an LLM API expects."""
    return [m.to_api_dict() for m in messages]


def messages_to_dicts(messages: list[Message]) -> list[dict]:
    """Serialise a list of Messages to JSON-safe dicts."""
    return [m.to_dict() for m in messages]


def messages_from_dicts(data: list[dict]) -> list[Message]:
    """Deserialise a list of dicts back into Message objects."""
    return [Message.from_dict(d) for d in data]
