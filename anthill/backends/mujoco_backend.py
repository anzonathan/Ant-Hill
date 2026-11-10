"""MuJoCo 3D physics backend (Milestone 6).

Importing this module never requires `mujoco` to be installed. Selecting or
instantiating `MuJoCoBackend` without `mujoco` installed raises a clear
ImportError with installation instructions.
"""

from __future__ import annotations

import importlib.util
from typing import Any

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose


def is_mujoco_available() -> bool:
    """Return True if the `mujoco` Python package is installed."""
    return importlib.util.find_spec("mujoco") is not None


class MuJoCoBackend:
    """3D rigid-body physics backend powered by the official `mujoco` package."""

    def __init__(self, substeps: int = 5) -> None:
        if not is_mujoco_available():
            raise ImportError(
                "MuJoCo backend selected, but 'mujoco' is not installed. "
                "Install it with: pip install -e \".[mujoco]\""
            )
        self.substeps = substeps

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Reset MuJoCo simulation scene."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.reset")

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn a robot model into the MuJoCo scene."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.spawn")

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Step MuJoCo physics for `dt` seconds."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.step")

    def get_state(self, name: str) -> AntState:
        """Return base pose and joint state for robot `name`."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.get_state")

    def get_observation(self, name: str) -> Observation:
        """Return raycast ranges using `mujoco.mj_ray` for robot `name`."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.get_observation")

    def check_collisions(self) -> list[Collision]:
        """Return contacts involving robots from `MjData.contact`."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.check_collisions")

    def render(self) -> None:
        """Sync passive MuJoCo viewer or offscreen renderer."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.render")

    def close(self) -> None:
        """Close MuJoCo viewer and release context."""
        raise NotImplementedError("TODO(Milestone 6): Implement MuJoCoBackend.close")
