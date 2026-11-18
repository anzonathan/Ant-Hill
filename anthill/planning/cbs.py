"""Conflict-Based Search (CBS) optimal multi-agent path planner (Milestone 5)."""

from __future__ import annotations

import heapq
import itertools
from typing import Any

from anthill.core.types import Path
from anthill.planning._common import (
    Cell,
    Constraint,
    SpaceTimeCell,
    cells_to_path,
    nearest_free_cell,
    occupancy,
    space_time_astar,
)
from anthill.planning.prioritized import plan as plan_prioritized
from anthill.worlds.grid import GridWorld


def _cell_at(path: list[SpaceTimeCell], t: int) -> Cell:
    if t < len(path):
        return (path[t][0], path[t][1])
    return (path[-1][0], path[-1][1])


def _first_conflict(
    paths: list[list[SpaceTimeCell]],
) -> tuple[str, int, int, int, int, int, int] | None:
    if len(paths) < 2:
        return None
    horizon = max(len(p) for p in paths)
    for t in range(horizon):
        for i in range(len(paths)):
            for j in range(i + 1, len(paths)):
                ci = _cell_at(paths[i], t)
                cj = _cell_at(paths[j], t)
                if ci == cj:
                    return ("v", i, j, ci[0], ci[1], t, 0)
                if t + 1 < horizon:
                    ni = _cell_at(paths[i], t + 1)
                    nj = _cell_at(paths[j], t + 1)
                    if ci == nj and cj == ni:
                        return ("e", i, j, ci[0], ci[1], t, 0)
    return None


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
    max_nodes: int = 500,
) -> dict[str, Path]:
    """Plan conflict-free multi-agent paths using CBS (capped for small instances)."""
    if not isinstance(world, GridWorld):
        raise TypeError("CBS planner requires a GridWorld instance.")
    if not starts:
        return {}

    names = sorted(starts)
    occ = occupancy(world, footprint_radius)
    rows, cols = occ.shape
    horizon = max(128, 8 * (rows + cols))

    start_cells: list[Cell] = []
    goal_cells: list[Cell] = []
    for name in names:
        s = nearest_free_cell(occ, world.world_to_cell(*starts[name]))
        g = nearest_free_cell(occ, world.world_to_cell(*goals[name]))
        if s is None or g is None:
            return plan_prioritized(world, starts, goals, footprint_radius)
        start_cells.append(s)
        goal_cells.append(g)

    counter = itertools.count()

    def low_level(
        agent: int,
        constraints: frozenset[Constraint],
    ) -> list[SpaceTimeCell] | None:
        return space_time_astar(
            occ,
            start_cells[agent],
            goal_cells[agent],
            constraints=set(constraints),
            max_time=horizon,
        )

    root_constraints: tuple[frozenset[Constraint], ...] = tuple(
        frozenset() for _ in names
    )
    root_paths: list[list[SpaceTimeCell]] = []
    for i in range(len(names)):
        p = low_level(i, root_constraints[i])
        if p is None:
            return plan_prioritized(world, starts, goals, footprint_radius)
        root_paths.append(p)

    root_cost = sum(len(p) - 1 for p in root_paths)
    heap: list[tuple[int, int, tuple[frozenset[Constraint], ...], list[list[SpaceTimeCell]]]] = [
        (root_cost, next(counter), root_constraints, root_paths)
    ]
    expanded = 0

    while heap and expanded < max_nodes:
        cost, _, constraints, paths = heapq.heappop(heap)
        expanded += 1

        conflict = _first_conflict(paths)
        if conflict is None:
            return {
                name: cells_to_path(
                    [(r, c) for r, c, _ in paths[idx]],
                    world,
                    starts[name],
                    goals[name],
                )
                for idx, name in enumerate(names)
            }

        kind, i, j, r, c, t, _ = conflict
        for agent in (i, j):
            new_constraints = list(constraints)
            agent_constraints = set(new_constraints[agent])
            if kind == "v":
                agent_constraints.add(("v", r, c, t))
            else:
                ci = _cell_at(paths[i], t)
                cj = _cell_at(paths[j], t)
                if agent == i:
                    ni = _cell_at(paths[i], t + 1)
                    agent_constraints.add(("e", ci[0], ci[1], ni[0], ni[1], t))
                else:
                    nj = _cell_at(paths[j], t + 1)
                    agent_constraints.add(("e", cj[0], cj[1], nj[0], nj[1], t))

            new_path = low_level(agent, frozenset(agent_constraints))
            if new_path is None:
                continue
            new_paths = list(paths)
            new_paths[agent] = new_path
            new_cost = sum(len(p) - 1 for p in new_paths)
            new_constraints[agent] = frozenset(agent_constraints)
            heapq.heappush(
                heap,
                (new_cost, next(counter), tuple(new_constraints), new_paths),
            )

    return plan_prioritized(world, starts, goals, footprint_radius)
