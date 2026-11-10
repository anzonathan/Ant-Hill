"""Core spatial, state, observation, and command dataclasses for Anthill."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

Path = list[tuple[float, float]]


@dataclass(frozen=True, slots=True)
class Pose:
    """2D planar robot pose (x, y in meters, theta in radians)."""

    x: float = 0.0
    y: float = 0.0
    theta: float = 0.0

    def as_tuple(self) -> tuple[float, float, float]:
        """Return (x, y, theta) tuple."""
        return (self.x, self.y, self.theta)

    def position(self) -> tuple[float, float]:
        """Return (x, y) planar coordinates."""
        return (self.x, self.y)

    def as_array(self) -> np.ndarray:
        """Return numpy array [x, y, theta]."""
        return np.array([self.x, self.y, self.theta], dtype=np.float64)

    def distance_to(self, other: Pose | tuple[float, float]) -> float:
        """Return Euclidean distance in the XY plane to another pose or (x, y) point."""
        ox, oy = (other.x, other.y) if isinstance(other, Pose) else (other[0], other[1])
        return math.hypot(self.x - ox, self.y - oy)


@dataclass(slots=True)
class BodyCommand:
    """Robot body-frame velocity and optional manipulator command.

    Coordinate convention (REP-103):
        vx: forward linear velocity (m/s)
        vy: lateral left linear velocity (m/s)
        wz: yaw angular velocity CCW around +z (rad/s)
    """

    vx: float = 0.0
    vy: float = 0.0
    wz: float = 0.0
    arm_positions: dict[str, float] | None = None
    gripper: float | None = None


@dataclass(slots=True)
class AntState:
    """Instantaneous kinematic and joint state of a single robot."""

    name: str
    pose: Pose = field(default_factory=Pose)
    vx: float = 0.0
    vy: float = 0.0
    wz: float = 0.0
    joint_positions: dict[str, float] = field(default_factory=dict)
    joint_velocities: dict[str, float] = field(default_factory=dict)
    carrying: str | None = None


@dataclass(slots=True)
class Observation:
    """Sensor observation returned by a simulation or hardware backend."""

    ranges: np.ndarray
    ray_angles: np.ndarray
    max_range: float
    image: np.ndarray | None = None


@dataclass(frozen=True, slots=True)
class Collision:
    """Record of a collision detected during a simulation step."""

    entity_a: str
    entity_b: str
    position: tuple[float, float]
    kind: str = "robot_obstacle"
