"""Simulation and hardware backend Protocol definition."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose


@runtime_checkable
class Backend(Protocol):
    """Unified simulation and hardware execution interface for Anthill swarms."""

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Reset backend state with the given world definition and random seed."""
        ...

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn a robot with `embodiment` and unique `name` at `pose`."""
        ...

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Advance the backend by `dt` seconds applying body velocity/arm commands."""
        ...

    def get_state(self, name: str) -> AntState:
        """Return current pose, velocity, and joint state for robot `name`."""
        ...

    def get_observation(self, name: str) -> Observation:
        """Return lidar-like range scan and optional camera image for robot `name`."""
        ...

    def check_collisions(self) -> list[Collision]:
        """Return all robot-obstacle and robot-robot collisions from the current step."""
        ...

    def render(self) -> None:
        """Render the current world and robot states."""
        ...

    def close(self) -> None:
        """Release any renderer, viewer, or hardware resources."""
        ...
