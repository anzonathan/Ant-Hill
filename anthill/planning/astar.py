"""Grid A* path planner with 8-connectivity and footprint inflation."""

from __future__ import annotations

import heapq
import math
from typing import Any

import numpy as np

from anthill.core.types import Path
from anthill.worlds.grid import GridWorld

_SQRT2 = math.sqrt(2.0)

# (dr, dc, step_cost) for the 8-connected neighborhood.
_DIRS: tuple[tuple[int, int, float], ...] = (
    (-1, 0, 1.0),
    (1, 0, 1.0),
    (0, -1, 1.0),
    (0, 1, 1.0),
    (-1, -1, _SQRT2),
    (-1, 1, _SQRT2),
    (1, -1, _SQRT2),
    (1, 1, _SQRT2),
)


def _octile(a: tuple[int, int], b: tuple[int, int]) -> float:
    """Octile heuristic: consistent and admissible for 8-connected grids."""
    dr = abs(a[0] - b[0])
    dc = abs(a[1] - b[1])
    return max(dr, dc) + (_SQRT2 - 1.0) * min(dr, dc)


def _astar_grid(
    occ: np.ndarray,
    start: tuple[int, int],
    goal: tuple[int, int],
) -> list[tuple[int, int]] | None:
    """Run 8-connected A* on boolean occupancy `occ`, returning cells or None."""
    rows, cols = occ.shape
    if start == goal:
        return [start]
    if occ[start] or occ[goal]:
        return None

    g_score = np.full((rows, cols), np.inf)
    g_score[start] = 0.0
    parent: dict[tuple[int, int], tuple[int, int]] = {}
    heap: list[tuple[float, tuple[int, int]]] = [(_octile(start, goal), start)]
    closed: set[tuple[int, int]] = set()

    while heap:
        _, cur = heapq.heappop(heap)
        if cur in closed:
            continue
        closed.add(cur)
        if cur == goal:
            break

        for dr, dc, cost in _DIRS:
            nr, nc = cur[0] + dr, cur[1] + dc
            if nr < 0 or nr >= rows or nc < 0 or nc >= cols:
                continue
            if occ[nr, nc]:
                continue
            # Prevent diagonal corner-cutting through occupied cells.
            if dr != 0 and dc != 0 and (occ[cur[0], nc] or occ[nr, cur[1]]):
                continue
            nxt = (nr, nc)
            ng = g_score[cur] + cost
            if ng < g_score[nxt]:
                g_score[nxt] = ng
                parent[nxt] = cur
                heapq.heappush(heap, (ng + _octile(nxt, goal), nxt))

    if goal not in parent:
        return None

    path: list[tuple[int, int]] = [goal]
    cur = goal
    while cur != start:
        cur = parent[cur]
        path.append(cur)
    path.reverse()
    return path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
) -> dict[str, Path]:
    """Plan independent 8-connected A* paths for each agent with footprint inflation."""
    if not isinstance(world, GridWorld):
        raise TypeError("A* planner requires a GridWorld instance.")

    occ = world.to_occupancy_grid(inflation_radius=footprint_radius)
    paths: dict[str, Path] = {}
    for name, start in starts.items():
        goal = goals[name]
        s_cell = world.world_to_cell(start[0], start[1])
        g_cell = world.world_to_cell(goal[0], goal[1])
        cells = _astar_grid(occ, s_cell, g_cell)
        if cells is None:
            paths[name] = []
        else:
            paths[name] = [world.cell_to_world(r, c) for r, c in cells]
    return paths
