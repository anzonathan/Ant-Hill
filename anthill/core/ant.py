"""Ant agent runtime state container."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, Path

if TYPE_CHECKING:
    from anthill.skills.base import Skill


@dataclass(slots=True)
class Ant:
    """Single robot member of a Colony."""

    name: str
    embodiment: Embodiment
    state: AntState
    active_skill: Skill | None = None
    current_task_id: str | None = None
    planned_path: Path = field(default_factory=list)
    idle_steps: int = 0
    distance_traveled: float = 0.0

    @property
    def is_idle(self) -> bool:
        """Return True when the ant has no active skill or its skill has finished."""
        return self.active_skill is None or self.active_skill.done()
