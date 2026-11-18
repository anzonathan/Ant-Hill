"""Ideal holonomic point/disc robot embodiment."""

from __future__ import annotations

from anthill.core.embodiment import DriveType, Embodiment


def make_point_robot(
    name: str = "point_robot",
    footprint_radius: float = 0.15,
    max_linear_speed: float = 1.2,
    max_angular_speed: float = 3.0,
    max_linear_accel: float = 5.0,
    max_angular_accel: float = 10.0,
) -> Embodiment:
    """Create a holonomic point/disc robot embodiment."""
    return Embodiment(
        name=name,
        drive=DriveType.HOLONOMIC,
        wheel_radius=0.05,
        wheel_base=0.20,
        max_linear_speed=max_linear_speed,
        max_angular_speed=max_angular_speed,
        max_linear_accel=max_linear_accel,
        max_angular_accel=max_angular_accel,
        footprint_radius=footprint_radius,
    )
