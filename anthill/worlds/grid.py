"""2D continuous and grid world representations with circular and rectangular obstacles."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CircleObstacle:
    """Circular obstacle in 2D space."""

    x: float
    y: float
    radius: float
    name: str = "circle"


@dataclass(frozen=True, slots=True)
class RectObstacle:
    """Axis-aligned rectangular obstacle in 2D space (`x_min`, `y_min`, `x_max`, `y_max`)."""

    x_min: float
    y_min: float
    x_max: float
    y_max: float
    name: str = "rect"


@dataclass(slots=True)
class GridWorld:
    """2D bounded environment containing circular and rectangular obstacles."""

    width: float = 10.0
    height: float = 10.0
    resolution: float = 0.25
    circles: list[CircleObstacle] = field(default_factory=list)
    rects: list[RectObstacle] = field(default_factory=list)
