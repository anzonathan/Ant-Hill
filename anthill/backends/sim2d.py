"""Fast pure-NumPy 2D kinematic backend (Milestone 2)."""

from __future__ import annotations

from typing import Any

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose


class Sim2DBackend:
    """Pure-NumPy 2D kinematic simulation backend."""

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Reset 2D simulation world."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.reset")

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn a robot in the 2D simulator."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.spawn")

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Step kinematic simulation by `dt` seconds."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.step")

    def get_state(self, name: str) -> AntState:
        """Get kinematic state of robot `name`."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.get_state")

    def get_observation(self, name: str) -> Observation:
        """Get simulated raycast observation for robot `name`."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.get_observation")

    def check_collisions(self) -> list[Collision]:
        """Return detected circle-obstacle and circle-circle collisions."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.check_collisions")

    def render(self) -> None:
        """Render 2D scene via Matplotlib."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.render")

    def close(self) -> None:
        """Close Matplotlib figure if open."""
        raise NotImplementedError("TODO(Milestone 2): Implement Sim2DBackend.close")
