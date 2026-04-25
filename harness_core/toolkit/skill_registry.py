"""
toolkit/skill_registry.py — Registry stub for future skills.

Mirrors ToolRegistry's interface so the two systems can evolve in parallel.
Skills are not yet integrated into AgentBlock; this module is a placeholder
that will be populated in a future phase.
"""
from __future__ import annotations
from typing import Type

from harness_core.toolkit.base_skill import BaseSkill


class SkillRegistry:
    """
    Collects BaseSkill subclasses by name.

    TODO (future phase):
    - Add schema generation for skill discovery
    - Wire into AgentBlock alongside ToolRegistry
    """

    def __init__(self) -> None:
        self._skills: dict[str, BaseSkill] = {}

    def register(self, cls: Type[BaseSkill]) -> None:
        instance = cls()
        if not instance.name:
            raise ValueError(f"Skill class {cls.__name__} has no name.")
        if instance.name in self._skills:
            raise ValueError(f"Skill '{instance.name}' is already registered.")
        self._skills[instance.name] = instance

    def get(self, name: str) -> BaseSkill | None:
        return self._skills.get(name)

    def all_skills(self) -> list[BaseSkill]:
        return list(self._skills.values())

    def all_names(self) -> list[str]:
        return list(self._skills.keys())


skill_registry = SkillRegistry()
