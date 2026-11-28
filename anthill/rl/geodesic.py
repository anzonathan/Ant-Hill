"""Geodesic (path) distance to the goal over an occupancy grid.

The reward uses the *path* distance to the goal, not the straight-line distance: with
straight-line progress a robot behind a wall is rewarded for pressing against it, a
classic local minimum. The field is a Dijkstra search from the goal cell over the
footprint-inflated occupancy grid, 8-connected, with no diagonal corner cutting (the
same moves as the A* planner), in metres.

Cells that cannot reach the goal (walled off, or a closed door on the only route) are
`inf`. `distance_at` falls back to the nearest free cell when the robot's own cell is
occupied (a moving obstacle can overlap the robot), so the value stays finite while a
route exists.
"""

from __future__ import annotations

import heapq
import math

import numpy as np

from anthill.planning._common import DIRS8, nearest_free_cell
from anthill.worlds.grid import GridWorld


def distance_field(occ: np.ndarray, goal_cell: tuple[int, int], resolution: float) -> np.ndarray:
    """Metres from every cell to `goal_cell` through free cells (`inf` if unreachable)."""
    rows, cols = occ.shape
    dist = np.full((rows, cols), np.inf)
    start = nearest_free_cell(occ, goal_cell)
    if start is None:
        return dist
    dist[start] = 0.0
    heap: list[tuple[float, int, int]] = [(0.0, start[0], start[1])]
    while heap:
        d, r, c = heapq.heappop(heap)
        if d > dist[r, c]:
            continue
        for dr, dc, step in DIRS8:
            nr, nc = r + dr, c + dc
            if nr < 0 or nr >= rows or nc < 0 or nc >= cols or occ[nr, nc]:
                continue
            if dr and dc and (occ[r, nc] or occ[nr, c]):  # no corner cutting
                continue
            nd = d + step * resolution
            if nd < dist[nr, nc]:
                dist[nr, nc] = nd
                heapq.heappush(heap, (nd, nr, nc))
    return dist


class GeodesicField:
    """Distance-to-goal field that is rebuilt only when the occupancy grid changes."""

    def __init__(self, goal: tuple[float, float], footprint: float) -> None:
        self.goal = goal
        self.footprint = footprint
        self.occ: np.ndarray | None = None
        self.dist: np.ndarray | None = None
        self.world: GridWorld | None = None
        self.rebuilds = 0

    def update(self, world: GridWorld) -> bool:
        """Recompute if `world`'s inflated occupancy differs; returns True if it changed."""
        occ = world.to_occupancy_grid(inflation_radius=self.footprint)
        if self.occ is not None and occ.shape == self.occ.shape and np.array_equal(occ, self.occ):
            self.world = world
            return False
        self.occ, self.world = occ, world
        self.dist = distance_field(occ, world.world_to_cell(*self.goal), world.resolution)
        self.rebuilds += 1
        return True

    def distance_at(self, x: float, y: float) -> float:
        """Path distance from (x, y) to the goal in metres; `inf` if no route exists."""
        assert self.dist is not None and self.occ is not None and self.world is not None
        cell = self.world.world_to_cell(x, y)
        if self.occ[cell]:
            free = nearest_free_cell(self.occ, cell)
            if free is None:
                return math.inf
            cell = free
        return float(self.dist[cell])


__all__ = ["GeodesicField", "distance_field"]
