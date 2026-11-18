"""Prioritized space-time multi-robot path planner (Milestone 5)."""

from __future__ import annotations

import math
from typing import Any

from anthill.core.types import Path
from anthill.planning._common import (
    Cell,
    Constraint,
    cells_to_path,
    nearest_free_cell,
    occupancy,
    space_time_astar,
)
from anthill.worlds.grid import GridWorld


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
) -> dict[str, Path]:
    """Plan deconflicted space-time paths using prioritized planning."""
    if not isinstance(world, GridWorld):
        raise TypeError("Prioritized planner requires a GridWorld instance.")

    occ = occupancy(world, footprint_radius)
    rows, cols = occ.shape
    horizon = max(64, 4 * (rows + cols))
    constraints: set[Constraint] = set()
    paths: dict[str, Path] = {}

    ordered = sorted(
        starts,
        key=lambda name: -math.hypot(
            starts[name][0] - goals[name][0], starts[name][1] - goals[name][1]
        ),
    )

    for name in ordered:
        start_xy = starts[name]
        goal_xy = goals[name]
        start = world.world_to_cell(start_xy[0], start_xy[1])
        goal = world.world_to_cell(goal_xy[0], goal_xy[1])
        free_start = nearest_free_cell(occ, start)
        free_goal = nearest_free_cell(occ, goal)
        if free_start is None or free_goal is None:
            paths[name] = []
            continue

        timed = space_time_astar(
            occ, free_start, free_goal, constraints=constraints, max_time=horizon
        )
        if timed is None:
            paths[name] = []
            continue

        cells: list[Cell] = [(r, c) for r, c, _ in timed]
        paths[name] = cells_to_path(cells, world, start_xy, goal_xy)

        for t, (r, c, _) in enumerate(timed):
            constraints.add(("v", r, c, t))
        for t in range(len(timed) - 1):
            r, c, _ = timed[t]
            nr, nc, _ = timed[t + 1]
            constraints.add(("e", r, c, nr, nc, t))
            constraints.add(("e", nr, nc, r, c, t))

        last_r, last_c, last_t = timed[-1]
        for t in range(last_t, horizon + 1):
            constraints.add(("v", last_r, last_c, t))

    return paths
