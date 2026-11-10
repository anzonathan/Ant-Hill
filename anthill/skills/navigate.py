"""Navigation skill with path planning and local path tracking (Milestone 3)."""

from __future__ import annotations

from typing import Any

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation


class NavigateSkill:
    """Navigate an ant along a planned path or directly to a goal pose."""

    def start(self, ant: Ant, goal: Any) -> None:
        """Start navigation toward `goal`."""
        raise NotImplementedError("TODO(Milestone 3): Implement NavigateSkill.start")

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Compute path-following velocity command."""
        raise NotImplementedError("TODO(Milestone 3): Implement NavigateSkill.step")

    def done(self) -> bool:
        """Return True when goal tolerance reached or timed out."""
        raise NotImplementedError("TODO(Milestone 3): Implement NavigateSkill.done")

    def success(self) -> bool:
        """Return True when goal tolerance reached without collision."""
        raise NotImplementedError("TODO(Milestone 3): Implement NavigateSkill.success")
