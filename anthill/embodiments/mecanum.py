"""4-wheel mecanum holonomic drive embodiment."""

from __future__ import annotations

from anthill.core.embodiment import DriveType, Embodiment, JointMap


def make_mecanum_robot(
    name: str = "mecanum",
    wheel_radius: float = 0.04,
    wheel_base: float = 0.20,
    wheel_base_x: float = 0.12,
    footprint_radius: float = 0.20,
    max_linear_speed: float = 1.0,
    max_angular_speed: float = 2.0,
    max_linear_accel: float = 4.0,
    max_angular_accel: float = 8.0,
) -> Embodiment:
    """Create a 4-wheel mecanum drive embodiment in X-roller configuration.

    Wheel ordering: `(wheel_fl, wheel_fr, wheel_rl, wheel_rr)`.
    `wheel_base` is full track width (`2 * ly`) and `wheel_base_x` is half-length `lx`.
    """
    return Embodiment(
        name=name,
        drive=DriveType.MECANUM,
        wheel_radius=wheel_radius,
        wheel_base=wheel_base,
        wheel_base_x=wheel_base_x,
        max_linear_speed=max_linear_speed,
        max_angular_speed=max_angular_speed,
        max_linear_accel=max_linear_accel,
        max_angular_accel=max_angular_accel,
        footprint_radius=footprint_radius,
        joint_map=JointMap(wheel_joints=("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr")),
    )
