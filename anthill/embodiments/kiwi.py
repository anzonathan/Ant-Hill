"""3-wheel omnidirectional kiwi drive embodiment."""

from __future__ import annotations

import math

from anthill.core.embodiment import DEFAULT_KIWI_ANGLES, DriveType, Embodiment, JointMap


def make_kiwi_robot(
    name: str = "kiwi",
    wheel_radius: float = 0.05,
    wheel_base: float = 0.15,
    wheel_angles: tuple[float, float, float] = DEFAULT_KIWI_ANGLES,
    footprint_radius: float = 0.18,
    max_linear_speed: float = 1.0,
    max_angular_speed: float = 2.5,
    max_linear_accel: float = 4.0,
    max_angular_accel: float = 8.0,
) -> Embodiment:
    """Create a 3-wheel omnidirectional kiwi drive embodiment.

    Default wheel mounting angles are `(0, 2*pi/3, 4*pi/3)` radians CCW from +x
    at radial distance `wheel_base` meters from the base center.
    """
    if len(wheel_angles) != 3:
        raise ValueError(f"Kiwi robot requires 3 wheel_angles, got {len(wheel_angles)}")
    for angle in wheel_angles:
        if not math.isfinite(angle):
            raise ValueError("wheel_angles must be finite floats in radians.")

    return Embodiment(
        name=name,
        drive=DriveType.KIWI,
        wheel_radius=wheel_radius,
        wheel_base=wheel_base,
        wheel_angles=wheel_angles,
        max_linear_speed=max_linear_speed,
        max_angular_speed=max_angular_speed,
        max_linear_accel=max_linear_accel,
        max_angular_accel=max_angular_accel,
        footprint_radius=footprint_radius,
        joint_map=JointMap(wheel_joints=("wheel_0", "wheel_1", "wheel_2")),
    )
