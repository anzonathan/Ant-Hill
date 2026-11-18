"""2-wheel non-holonomic differential drive embodiment."""

from __future__ import annotations

from anthill.core.embodiment import DriveType, Embodiment, JointMap


def make_diff_drive_robot(
    name: str = "diff_drive",
    wheel_radius: float = 0.05,
    wheel_base: float = 0.22,
    footprint_radius: float = 0.16,
    max_linear_speed: float = 0.9,
    max_angular_speed: float = 2.5,
    max_linear_accel: float = 3.5,
    max_angular_accel: float = 8.0,
) -> Embodiment:
    """Create a 2-wheel non-holonomic differential drive embodiment.

    Wheel ordering: `(wheel_left, wheel_right)` separated by track width `wheel_base`.
    """
    return Embodiment(
        name=name,
        drive=DriveType.DIFF,
        wheel_radius=wheel_radius,
        wheel_base=wheel_base,
        max_linear_speed=max_linear_speed,
        max_angular_speed=max_angular_speed,
        max_linear_accel=max_linear_accel,
        max_angular_accel=max_angular_accel,
        footprint_radius=footprint_radius,
        joint_map=JointMap(wheel_joints=("wheel_left", "wheel_right")),
    )
