"""Ant Colony Optimization (ACO) multi-path and task-routing planner (Milestone 5)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from anthill.core.types import Path
from anthill.planning._common import (
    Cell,
    cells_to_path,
    nearest_free_cell,
    occupancy,
    octile,
)
from anthill.worlds.grid import GridWorld

_NEIGHBORS: tuple[tuple[int, int], ...] = (
    (-1, 0),
    (1, 0),
    (0, -1),
    (0, 1),
    (-1, -1),
    (-1, 1),
    (1, -1),
    (1, 1),
)


def _plan_one(
    occ: np.ndarray,
    start: Cell,
    goal: Cell,
    rng: np.random.Generator,
    iterations: int = 20,
    n_ants: int = 10,
    alpha: float = 1.0,
    beta: float = 2.0,
    evaporation: float = 0.35,
) -> list[Cell] | None:
    rows, cols = occ.shape
    if start == goal:
        return [start]
    if occ[start] or occ[goal]:
        return None

    pheromone = np.full((rows, cols), 0.1, dtype=np.float64)
    best_path: list[Cell] | None = None
    best_cost = math.inf
    max_steps = 2 * (rows + cols) + 10

    for _ in range(iterations):
        iteration_paths: list[list[Cell]] = []
        for _ in range(n_ants):
            path: list[Cell] = [start]
            visited = {start}
            cur = start
            for _ in range(max_steps):
                if cur == goal:
                    break
                options: list[tuple[Cell, float]] = []
                for dr, dc in _NEIGHBORS:
                    nr, nc = cur[0] + dr, cur[1] + dc
                    if nr < 0 or nr >= rows or nc < 0 or nc >= cols:
                        continue
                    if occ[nr, nc] or (nr, nc) in visited:
                        continue
                    if dr != 0 and dc != 0 and (occ[cur[0], nc] or occ[nr, cur[1]]):
                        continue
                    nxt = (nr, nc)
                    tau = max(pheromone[nxt], 1e-12) ** alpha
                    eta = 1.0 / (octile(nxt, goal) + 1e-6) ** beta
                    options.append((nxt, tau * eta))
                if not options:
                    break
                weights = np.array([w for _, w in options], dtype=np.float64)
                total = float(weights.sum())
                if total <= 0.0:
                    probs = np.full(len(options), 1.0 / len(options))
                else:
                    probs = weights / total
                idx = int(rng.choice(len(options), p=probs))
                cur = options[idx][0]
                path.append(cur)
                visited.add(cur)
            if path[-1] == goal:
                iteration_paths.append(path)
                cost = float(len(path) - 1)
                if cost < best_cost:
                    best_cost = cost
                    best_path = list(path)

        pheromone *= 1.0 - evaporation
        for path in iteration_paths:
            deposit = 1.0 / max(1.0, float(len(path) - 1))
            for r, c in path:
                pheromone[r, c] += deposit

    return best_path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
    seed: int | None = None,
) -> dict[str, Path]:
    """Plan pheromone-guided paths using Ant Colony Optimization."""
    if not isinstance(world, GridWorld):
        raise TypeError("ACO planner requires a GridWorld instance.")
    occ = occupancy(world, footprint_radius)
    rng = np.random.default_rng(seed)
    paths: dict[str, Path] = {}

    for name, start_xy in starts.items():
        goal_xy = goals[name]
        start = nearest_free_cell(occ, world.world_to_cell(start_xy[0], start_xy[1]))
        goal = nearest_free_cell(occ, world.world_to_cell(goal_xy[0], goal_xy[1]))
        if start is None or goal is None:
            paths[name] = []
            continue
        cells = _plan_one(occ, start, goal, rng)
        if cells is None:
            paths[name] = []
        else:
            paths[name] = cells_to_path(cells, world, start_xy, goal_xy)
    return paths
