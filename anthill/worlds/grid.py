"""2D continuous and grid world representations with circular and rectangular obstacles."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from anthill.core.trails import Trails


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
class WorldObject:
    """Manipulable object in the environment for pick-and-place tasks."""

    id: str
    x: float
    y: float
    radius: float = 0.08
    carried_by: str | None = None


@dataclass(slots=True)
class GridWorld:
    """2D bounded environment containing circular and rectangular obstacles."""

    width: float = 10.0
    height: float = 10.0
    resolution: float = 0.25
    circles: list[CircleObstacle] = field(default_factory=list)
    rects: list[RectObstacle] = field(default_factory=list)
    objects: list[WorldObject] = field(default_factory=list)

    def check_disc_obstacle_collisions(
        self,
        x: float,
        y: float,
        radius: float,
    ) -> list[str]:
        """Return names of all world boundaries or obstacles overlapping disc `(x, y, radius)`."""
        hits: list[str] = []
        out_of_bounds = (
            x - radius < 0.0
            or x + radius > self.width
            or y - radius < 0.0
            or y + radius > self.height
        )
        if out_of_bounds:
            hits.append("wall")

        for c in self.circles:
            if math.hypot(x - c.x, y - c.y) < (radius + c.radius):
                hits.append(c.name)

        for r in self.rects:
            cx = min(max(x, r.x_min), r.x_max)
            cy = min(max(y, r.y_min), r.y_max)
            if math.hypot(x - cx, y - cy) < radius or (
                r.x_min <= x <= r.x_max and r.y_min <= y <= r.y_max
            ):
                hits.append(r.name)

        return hits

    def world_to_cell(self, x: float, y: float) -> tuple[int, int]:
        """Convert world coordinates (x, y) in meters to clamped grid (row, col)."""
        cols = max(1, int(math.ceil(self.width / self.resolution)))
        rows = max(1, int(math.ceil(self.height / self.resolution)))
        col = int(np.clip(math.floor(x / self.resolution), 0, cols - 1))
        row = int(np.clip(math.floor(y / self.resolution), 0, rows - 1))
        return (row, col)

    def cell_to_world(self, row: int, col: int) -> tuple[float, float]:
        """Convert grid (row, col) to cell-center world coordinates (x, y) in meters."""
        x = (col + 0.5) * self.resolution
        y = (row + 0.5) * self.resolution
        return (x, y)

    def to_occupancy_grid(self, inflation_radius: float = 0.0) -> np.ndarray:
        """Rasterize obstacles into a boolean `(rows, cols)` occupancy array with inflation."""
        cols = max(1, int(math.ceil(self.width / self.resolution)))
        rows = max(1, int(math.ceil(self.height / self.resolution)))
        xs = (np.arange(cols, dtype=np.float64) + 0.5) * self.resolution
        ys = (np.arange(rows, dtype=np.float64) + 0.5) * self.resolution
        gx, gy = np.meshgrid(xs, ys)

        occ = np.zeros((rows, cols), dtype=bool)
        if inflation_radius > 0.0:
            occ |= (
                (gx < inflation_radius)
                | (gx > self.width - inflation_radius)
                | (gy < inflation_radius)
                | (gy > self.height - inflation_radius)
            )

        for c in self.circles:
            r_eff = c.radius + inflation_radius
            occ |= (gx - c.x) ** 2 + (gy - c.y) ** 2 <= r_eff**2

        for r in self.rects:
            dx = np.maximum(np.maximum(r.x_min - gx, 0.0), gx - r.x_max)
            dy = np.maximum(np.maximum(r.y_min - gy, 0.0), gy - r.y_max)
            occ |= (dx**2 + dy**2) <= inflation_radius**2

        return occ

    def to_trails(self, inflation_radius: float = 0.0) -> Trails:
        """Create a `Trails` instance initialized with this world's occupancy grid."""
        occ = self.to_occupancy_grid(inflation_radius=inflation_radius)
        return Trails(
            width=self.width,
            height=self.height,
            resolution=self.resolution,
            occupancy=occ,
        )
