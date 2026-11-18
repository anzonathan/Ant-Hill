"""Continuous 2D RRT* path planner (Milestone 5)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from anthill.core.types import Path
from anthill.worlds.grid import GridWorld

Point = tuple[float, float]


def _clearance_free(world: GridWorld, x: float, y: float, radius: float) -> bool:
    return not world.check_disc_obstacle_collisions(x, y, radius)


def _segment_free(
    world: GridWorld,
    a: Point,
    b: Point,
    radius: float,
    step: float,
) -> bool:
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    samples = max(2, int(math.ceil(dist / max(step, 1e-3))))
    for i in range(samples + 1):
        t = i / samples
        x = a[0] + (b[0] - a[0]) * t
        y = a[1] + (b[1] - a[1]) * t
        if not _clearance_free(world, x, y, radius):
            return False
    return True


def _steer(a: Point, b: Point, max_step: float) -> Point:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    dist = math.hypot(dx, dy)
    if dist <= max_step or dist < 1e-12:
        return b
    scale = max_step / dist
    return (a[0] + dx * scale, a[1] + dy * scale)


def _plan_one(
    world: GridWorld,
    start: Point,
    goal: Point,
    footprint_radius: float,
    rng: np.random.Generator,
    max_iterations: int = 1500,
    max_step: float = 0.6,
    goal_bias: float = 0.1,
) -> Path:
    if not _clearance_free(world, start[0], start[1], footprint_radius):
        return []
    if not _clearance_free(world, goal[0], goal[1], footprint_radius):
        return []

    check_step = max(0.02, footprint_radius * 0.5)
    if _segment_free(world, start, goal, footprint_radius, check_step):
        return [start, goal]

    nodes: list[Point] = [start]
    parents: list[int] = [-1]
    costs: list[float] = [0.0]
    goal_parent: int | None = None

    for _ in range(max_iterations):
        if rng.random() < goal_bias:
            sample = goal
        else:
            sample = (float(rng.uniform(0.0, world.width)), float(rng.uniform(0.0, world.height)))

        dists = [math.hypot(n[0] - sample[0], n[1] - sample[1]) for n in nodes]
        nearest_idx = int(np.argmin(dists))
        new_node = _steer(nodes[nearest_idx], sample, max_step)
        if not _clearance_free(world, new_node[0], new_node[1], footprint_radius):
            continue
        if not _segment_free(
            world, nodes[nearest_idx], new_node, footprint_radius, check_step
        ):
            continue

        radius = min(3.0 * max_step, 1.5 * math.sqrt(math.log(len(nodes) + 1) / (len(nodes) + 1)))
        radius = max(radius, max_step)
        near = [
            i
            for i, n in enumerate(nodes)
            if math.hypot(n[0] - new_node[0], n[1] - new_node[1]) <= radius
        ]

        best_parent = nearest_idx
        best_cost = costs[nearest_idx] + math.hypot(
            new_node[0] - nodes[nearest_idx][0], new_node[1] - nodes[nearest_idx][1]
        )
        for idx in near:
            candidate_cost = costs[idx] + math.hypot(
                new_node[0] - nodes[idx][0], new_node[1] - nodes[idx][1]
            )
            if candidate_cost < best_cost and _segment_free(
                world, nodes[idx], new_node, footprint_radius, check_step
            ):
                best_parent = idx
                best_cost = candidate_cost

        new_idx = len(nodes)
        nodes.append(new_node)
        parents.append(best_parent)
        costs.append(best_cost)

        for idx in near:
            if idx == best_parent:
                continue
            rewired_cost = best_cost + math.hypot(
                new_node[0] - nodes[idx][0], new_node[1] - nodes[idx][1]
            )
            if rewired_cost + 1e-9 < costs[idx] and _segment_free(
                world, new_node, nodes[idx], footprint_radius, check_step
            ):
                parents[idx] = new_idx
                costs[idx] = rewired_cost

        if math.hypot(new_node[0] - goal[0], new_node[1] - goal[1]) <= max_step:
            if _segment_free(world, new_node, goal, footprint_radius, check_step):
                goal_parent = new_idx
                nodes.append(goal)
                parents.append(goal_parent)
                costs.append(best_cost + math.hypot(
                    new_node[0] - goal[0], new_node[1] - goal[1]
                ))
                break

    if goal_parent is None:
        return []

    path: list[Point] = []
    idx = len(nodes) - 1
    while idx != -1:
        path.append(nodes[idx])
        idx = parents[idx]
    path.reverse()
    path[0] = start
    path[-1] = goal
    return path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
    seed: int | None = None,
) -> dict[str, Path]:
    """Plan continuous collision-free paths using RRT*."""
    if not isinstance(world, GridWorld):
        raise TypeError("RRT* planner requires a GridWorld instance.")
    rng = np.random.default_rng(seed)
    return {
        name: _plan_one(
            world,
            (float(start[0]), float(start[1])),
            (float(goals[name][0]), float(goals[name][1])),
            footprint_radius,
            rng,
        )
        for name, start in starts.items()
    }
