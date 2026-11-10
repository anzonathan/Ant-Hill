"""Robot embodiment abstraction and inverse/forward drive kinematics."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

import numpy as np


class DriveType(str, Enum):
    """Supported mobile base drive kinematics."""

    KIWI = "kiwi"
    MECANUM = "mecanum"
    DIFF = "diff"
    HOLONOMIC = "holonomic"


@dataclass(frozen=True, slots=True)
class ArmSpec:
    """Specification for an onboard robotic manipulator arm."""

    name: str
    dof: int
    joint_names: tuple[str, ...] = ()
    gripper_joint: str | None = None
    reach_radius: float = 0.25


@dataclass(frozen=True, slots=True)
class JointMap:
    """Mapping from logical joint groups to URDF/MJCF joint names."""

    wheel_joints: tuple[str, ...] = ()
    arm_joints: tuple[str, ...] = ()
    gripper_joints: tuple[str, ...] = ()


DEFAULT_KIWI_ANGLES: tuple[float, float, float] = (
    0.0,
    2.0 * math.pi / 3.0,
    4.0 * math.pi / 3.0,
)


@dataclass(frozen=True, slots=True)
class Embodiment:
    """Hardware-agnostic description of a robot's geometry, limits, and joints.

    Coordinate and sign conventions:
    - Body frame follows REP-103: +x forward, +y left, +z up (CCW yaw positive).
    - DIFF: 2 wheels ordered [left, right] with track width `wheel_base`.
    - KIWI: 3 omni wheels ordered [w0, w1, w2] mounted at radial distance `wheel_base`
      and angles `wheel_angles` (default 0, 2pi/3, 4pi/3 rad CCW from +x).
      Positive wheel angular velocity drives the contact point in the CCW tangential
      direction (-sin(alpha), cos(alpha)).
    - MECANUM: 4 wheels ordered [front_left, front_right, rear_left, rear_right]
      in standard X-roller layout with half-track `ly = wheel_base / 2` and
      half-wheelbase `lx = wheel_base_x` (defaults to `wheel_base / 2`).
    - HOLONOMIC: Ideal planar base returning `[vx, vy, wz]` directly.
    """

    name: str
    drive: DriveType
    wheel_radius: float = 0.05
    wheel_base: float = 0.20
    wheel_base_x: float | None = None
    wheel_angles: tuple[float, ...] = DEFAULT_KIWI_ANGLES
    max_linear_speed: float = 1.0
    max_angular_speed: float = 2.0
    max_linear_accel: float = 4.0
    max_angular_accel: float = 8.0
    footprint_radius: float = 0.15
    urdf_path: str | None = None
    mjcf_path: str | None = None
    joint_map: JointMap = field(default_factory=JointMap)
    arm: ArmSpec | None = None

    @property
    def is_holonomic(self) -> bool:
        """Return True if the drive base can move instantaneously in +y."""
        return self.drive in (DriveType.KIWI, DriveType.MECANUM, DriveType.HOLONOMIC)

    def body_to_wheel_velocities(self, vx: float, vy: float, wz: float) -> np.ndarray:
        """Compute wheel angular velocities (rad/s) from body velocity (vx, vy, wz)."""
        r = self.wheel_radius
        if r <= 0.0:
            raise ValueError(f"wheel_radius must be positive, got {r}")

        if self.drive == DriveType.DIFF:
            half_track = 0.5 * self.wheel_base
            w_left = (vx - wz * half_track) / r
            w_right = (vx + wz * half_track) / r
            return np.array([w_left, w_right], dtype=np.float64)

        if self.drive == DriveType.KIWI:
            dist = self.wheel_base
            omegas = [
                (-math.sin(alpha) * vx + math.cos(alpha) * vy + dist * wz) / r
                for alpha in self.wheel_angles
            ]
            return np.asarray(omegas, dtype=np.float64)

        if self.drive == DriveType.MECANUM:
            ly = 0.5 * self.wheel_base
            lx = self.wheel_base_x if self.wheel_base_x is not None else ly
            geom = lx + ly
            w_fl = (vx - vy - geom * wz) / r
            w_fr = (vx + vy + geom * wz) / r
            w_rl = (vx + vy - geom * wz) / r
            w_rr = (vx - vy + geom * wz) / r
            return np.array([w_fl, w_fr, w_rl, w_rr], dtype=np.float64)

        if self.drive == DriveType.HOLONOMIC:
            return np.array([vx, vy, wz], dtype=np.float64)

        raise ValueError(f"Unsupported drive type: {self.drive}")

    def wheel_to_body_velocities(self, wheel_velocities: np.ndarray) -> tuple[float, float, float]:
        """Compute body velocity (vx, vy, wz) from wheel angular velocities (rad/s)."""
        w = np.asarray(wheel_velocities, dtype=np.float64)
        r = self.wheel_radius

        if self.drive == DriveType.DIFF:
            if w.shape != (2,):
                raise ValueError(f"DIFF drive expects 2 wheel velocities, got shape {w.shape}")
            vx = 0.5 * r * float(w[0] + w[1])
            vy = 0.0
            wz = r * float(w[1] - w[0]) / self.wheel_base
            return (vx, vy, wz)

        if self.drive == DriveType.KIWI:
            n = len(self.wheel_angles)
            if w.shape != (n,):
                raise ValueError(f"KIWI drive expects {n} wheel velocities, got shape {w.shape}")
            dist = self.wheel_base
            j_mat = np.array(
                [[-math.sin(a), math.cos(a), dist] for a in self.wheel_angles],
                dtype=np.float64,
            ) / r
            body_v, _, _, _ = np.linalg.lstsq(j_mat, w, rcond=None)
            return (float(body_v[0]), float(body_v[1]), float(body_v[2]))

        if self.drive == DriveType.MECANUM:
            if w.shape != (4,):
                raise ValueError(f"MECANUM drive expects 4 wheel velocities, got shape {w.shape}")
            ly = 0.5 * self.wheel_base
            lx = self.wheel_base_x if self.wheel_base_x is not None else ly
            geom = lx + ly
            vx = 0.25 * r * float(w[0] + w[1] + w[2] + w[3])
            vy = 0.25 * r * float(-w[0] + w[1] + w[2] - w[3])
            wz = (0.25 * r / geom) * float(-w[0] + w[1] - w[2] + w[3])
            return (vx, vy, wz)

        if self.drive == DriveType.HOLONOMIC:
            if w.shape != (3,):
                raise ValueError(f"HOLONOMIC drive expects 3 values, got shape {w.shape}")
            return (float(w[0]), float(w[1]), float(w[2]))

        raise ValueError(f"Unsupported drive type: {self.drive}")
