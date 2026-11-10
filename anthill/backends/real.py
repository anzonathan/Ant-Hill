"""Hardware sim-to-real backend stub for physical robots."""

from __future__ import annotations

from typing import Any

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose


class RealBackend:
    """Stub hardware backend for deploying Anthill controllers to physical robots."""

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Initialize transport connections to physical robots."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.reset not implemented.")

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Bind a physical robot node with `name` and initial `pose`."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.spawn not implemented.")

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Publish velocity and actuator commands to physical robots."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.step not implemented.")

    def get_state(self, name: str) -> AntState:
        """Read odometry and joint encoder feedback from robot `name`."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.get_state not implemented.")

    def get_observation(self, name: str) -> Observation:
        """Read LiDAR scan and camera frame from robot `name`."""
        raise NotImplementedError(
            "TODO(RealHardware): RealBackend.get_observation not implemented."
        )

    def check_collisions(self) -> list[Collision]:
        """Check bumper/current-spike collision flags on hardware."""
        raise NotImplementedError(
            "TODO(RealHardware): RealBackend.check_collisions not implemented."
        )

    def render(self) -> None:
        """No-op or telemetry visualization hook on physical hardware."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.render not implemented.")

    def close(self) -> None:
        """Send zero-velocity stop commands and close hardware sockets."""
        raise NotImplementedError("TODO(RealHardware): RealBackend.close not implemented.")
