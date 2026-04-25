"""
toolkit/base_skill.py — Stub base class for future skills.

Skills differ from tools in that they can orchestrate multiple steps,
maintain state between calls, and may emit structured outputs beyond
a single string. This stub establishes the interface; full skill support
is a future phase.
"""
from __future__ import annotations
from abc import ABC, abstractmethod


class BaseSkill(ABC):
    """
    Abstract base for all skills.

    A skill is a reusable, composable capability that an agent can invoke.
    Unlike tools (single-call, text-in/text-out), skills may span multiple
    steps and return structured data.

    TODO (future phase):
    - Define input/output schema (similar to tool parameters_schema)
    - Integrate with SkillRegistry for discovery and schema generation
    - Add AgentBlock support for skill calling alongside tool calling
    """

    name: str = ""
    description: str = ""

    @abstractmethod
    def run(self, args: dict) -> str:
        """Execute the skill and return a string result."""
