"""Skill Protocol definition for low-level robot behaviors."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation


@runtime_checkable
class Skill(Protocol):
    """Feedback policy executed at the fast control loop rate (default 50 Hz)."""

    def start(self, ant: Ant, goal: Any) -> None:
        """Initialize the skill for `ant` toward `goal`."""
        ...

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Compute one control step given current `ant` state and sensor `obs`."""
        ...

    def done(self) -> bool:
        """Return True if the skill has terminated (either succeeded or failed)."""
        ...

    def success(self) -> bool:
        """Return True if the skill achieved its goal."""
        ...
