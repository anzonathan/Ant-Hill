"""Pick and place manipulation skills."""

from __future__ import annotations

from typing import Any

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation


class PickSkill:
    """Skill for picking up an object within manipulator reach."""

    def start(self, ant: Ant, goal: Any) -> None:
        """Initialize pick trajectory toward target object/pose."""
        raise NotImplementedError("TODO(Milestone 4): Implement PickSkill.start")

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Step arm/gripper command for picking."""
        raise NotImplementedError("TODO(Milestone 4): Implement PickSkill.step")

    def done(self) -> bool:
        """Return True when pick action completes."""
        raise NotImplementedError("TODO(Milestone 4): Implement PickSkill.done")

    def success(self) -> bool:
        """Return True when target object is grasped."""
        raise NotImplementedError("TODO(Milestone 4): Implement PickSkill.success")


class PlaceSkill:
    """Skill for placing a carried object at a target location."""

    def start(self, ant: Ant, goal: Any) -> None:
        """Initialize place trajectory toward target drop pose."""
        raise NotImplementedError("TODO(Milestone 4): Implement PlaceSkill.start")

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Step arm/gripper command for placing."""
        raise NotImplementedError("TODO(Milestone 4): Implement PlaceSkill.step")

    def done(self) -> bool:
        """Return True when place action completes."""
        raise NotImplementedError("TODO(Milestone 4): Implement PlaceSkill.done")

    def success(self) -> bool:
        """Return True when carried object is released at goal."""
        raise NotImplementedError("TODO(Milestone 4): Implement PlaceSkill.success")
