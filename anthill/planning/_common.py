"""Shared grid and space-time planning helpers for Anthill planners."""

from __future__ import annotations

import heapq
import math
from collections import deque
from typing import Any

import numpy as np

from anthill.worlds.grid import GridWorld

SQRT2 = math.sqrt(2.0)

DIRS8: tuple[tuple[int, int, float], ...] = (
    (-1, 0, 1.0),
    (1, 0, 1.0),
    (0, -1, 1.0),
    (0, 1, 1.0),
    (-1, -1, SQRT2),
    (-1, 1, SQRT2),
    (1, -1, SQRT2),
    (1, 1, SQRT2),
)

Cell = tuple[int, int]
SpaceTimeCell = tuple[int, int, int]
Constraint = tuple[Any, ...]


def octile(a: Cell, b: Cell) -> float:
    """Return the octile distance between two grid cells."""
    dr = abs(a[0] - b[0])
    dc = abs(a[1] - b[1])
    return max(dr, dc) + (SQRT2 - 1.0) * min(dr, dc)


def occupancy(world: Any, footprint_radius: float = 0.0) -> np.ndarray:
    """Return a boolean occupancy grid for `world`, inflated by `footprint_radius`."""
    if not isinstance(world, GridWorld):
        raise TypeError("Grid planners require a GridWorld instance.")
    return world.to_occupancy_grid(inflation_radius=footprint_radius)


def nearest_free_cell(occ: np.ndarray, cell: Cell) -> Cell | None:
    """Find the closest free cell to `cell` using a bounded breadth-first search."""
    rows, cols = occ.shape
    r0 = int(np.clip(cell[0], 0, rows - 1))
    c0 = int(np.clip(cell[1], 0, cols - 1))
    if not occ[r0, c0]:
        return (r0, c0)

    seen = {(r0, c0)}
    queue: deque[Cell] = deque([(r0, c0)])
    while queue:
        r, c = queue.popleft()
        for dr, dc, _ in DIRS8:
            nr, nc = r + dr, c + dc
            if nr < 0 or nr >= rows or nc < 0 or nc >= cols:
                continue
            if (nr, nc) in seen:
                continue
            if not occ[nr, nc]:
                return (nr, nc)
            seen.add((nr, nc))
            queue.append((nr, nc))
    return None


def cells_to_path(
    cells: list[Cell],
    world: GridWorld,
    start: tuple[float, float],
    goal: tuple[float, float],
) -> list[tuple[float, float]]:
    """Convert grid cells to world waypoints, preserving the exact start and goal."""
    path = [world.cell_to_world(r, c) for r, c in cells]
    if path:
        path[0] = (float(start[0]), float(start[1]))
        path[-1] = (float(goal[0]), float(goal[1]))
    return path


def _diagonal_ok(occ: np.ndarray, r: int, c: int, nr: int, nc: int) -> bool:
    """Return True when a diagonal step does not cut an occupied corner."""
    return not (occ[r, nc] or occ[nr, c])


def space_time_astar(
    occ: np.ndarray,
    start: Cell,
    goal: Cell,
    constraints: set[Constraint] | None = None,
    max_time: int = 512,
) -> list[SpaceTimeCell] | None:
    """Plan a minimum-time path through an occupancy grid with space-time constraints.

    Constraints use the form ``("v", row, col, t)`` to forbid a vertex and
    ``("e", row, col, next_row, next_col, t)`` to forbid an edge traversed from
    time ``t`` to ``t + 1``.
    """
    constraints = constraints or set()
    rows, cols = occ.shape
    start_state: SpaceTimeCell = (start[0], start[1], 0)
    if start == goal:
        return [start_state]

    blocked_v: set[tuple[int, int, int]] = set()
    blocked_e: set[tuple[int, int, int, int, int]] = set()
    for con in constraints:
        if con[0] == "v":
            blocked_v.add((int(con[1]), int(con[2]), int(con[3])))
        elif con[0] == "e":
            blocked_e.add(
                (int(con[1]), int(con[2]), int(con[3]), int(con[4]), int(con[5]))
            )

    def vertex_free(r: int, c: int, t: int) -> bool:
        if r < 0 or r >= rows or c < 0 or c >= cols or occ[r, c]:
            return False
        return (r, c, t) not in blocked_v

    if not vertex_free(start[0], start[1], 0):
        return None

    g_score: dict[SpaceTimeCell, float] = {start_state: 0.0}
    parent: dict[SpaceTimeCell, SpaceTimeCell] = {}
    heap: list[tuple[float, int, SpaceTimeCell]] = [
        (octile(start, goal), 0, start_state)
    ]
    closed: set[SpaceTimeCell] = set()
    counter = 1
    best_goal: SpaceTimeCell | None = None

    while heap:
        _, _, state = heapq.heappop(heap)
        if state in closed:
            continue
        closed.add(state)
        r, c, t = state
        if (r, c) == goal:
            best_goal = state
            break
        if t >= max_time:
            continue

        nt = t + 1
        moves: list[tuple[int, int, float]] = [(0, 0, 1.0), *DIRS8]
        for dr, dc, cost in moves:
            nr, nc = r + dr, c + dc
            if not vertex_free(nr, nc, nt):
                continue
            if dr != 0 and dc != 0 and not _diagonal_ok(occ, r, c, nr, nc):
                continue
            if (r, c, nr, nc, t) in blocked_e:
                continue
            nxt: SpaceTimeCell = (nr, nc, nt)
            ng = g_score[state] + cost
            if ng < g_score.get(nxt, math.inf):
                g_score[nxt] = ng
                parent[nxt] = state
                heapq.heappush(heap, (ng + octile((nr, nc), goal), counter, nxt))
                counter += 1

    if best_goal is None:
        return None

    path: list[SpaceTimeCell] = [best_goal]
    cur = best_goal
    while cur != start_state:
        cur = parent[cur]
        path.append(cur)
    path.reverse()
    return path
