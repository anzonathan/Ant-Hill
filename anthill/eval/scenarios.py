"""Seeded evaluation scenarios for Anthill benchmarks (Milestone 5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from anthill.core.task import Task
from anthill.worlds.builder import add_random_obstacles, make_empty_world
from anthill.worlds.grid import GridWorld, RectObstacle
from anthill.worlds.warehouse import make_warehouse_world

SCENARIO_NAMES: tuple[str, ...] = ("empty", "warehouse", "cluttered", "corridor")


@dataclass(frozen=True, slots=True)
class Scenario:
    """Deterministic benchmark scenario with world, agent starts, and tasks."""

    name: str
    world: GridWorld
    starts: dict[str, tuple[float, float]]
    goals: dict[str, tuple[float, float]]
    tasks: tuple[Task, ...]

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def keys(self) -> tuple[str, ...]:
        return ("name", "world", "starts", "goals", "tasks")

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in self.keys()}


def _corridor_world(seed: int) -> GridWorld:
    world = make_empty_world(12.0, 8.0, 0.5)
    world.rects.extend(
        [
            RectObstacle(x_min=0.0, y_min=5.5, x_max=4.5, y_max=8.0, name="corridor_nw"),
            RectObstacle(x_min=7.5, y_min=5.5, x_max=12.0, y_max=8.0, name="corridor_ne"),
            RectObstacle(x_min=0.0, y_min=0.0, x_max=4.5, y_max=2.5, name="corridor_sw"),
            RectObstacle(x_min=7.5, y_min=0.0, x_max=12.0, y_max=2.5, name="corridor_se"),
            RectObstacle(x_min=5.5, y_min=3.0, x_max=6.5, y_max=5.0, name="corridor_pillar"),
        ]
    )
    return world


def _cluttered_world(seed: int) -> GridWorld:
    world = make_empty_world(12.0, 8.0, 0.5)
    add_random_obstacles(world, n=7, seed=seed)
    return world


def _pick_starts_and_goals(
    world: GridWorld,
    seed: int,
    n_agents: int,
    footprint_radius: float = 0.18,
) -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    occ = world.to_occupancy_grid(inflation_radius=footprint_radius)
    free = np.argwhere(~occ)
    if free.shape[0] < 2 * n_agents:
        raise ValueError(
            f"Scenario world has too few free cells for {n_agents} agents."
        )
    rng = np.random.default_rng(seed)
    idx = rng.choice(free.shape[0], size=2 * n_agents, replace=False)
    points = [world.cell_to_world(int(r), int(c)) for r, c in free[idx]]
    starts = {f"ant_{i}": points[i] for i in range(n_agents)}
    goals = {f"ant_{i}": points[n_agents + i] for i in range(n_agents)}
    return starts, goals


def get_scenario(name: str, seed: int = 42) -> Scenario:
    """Build a deterministic benchmark scenario by name."""
    key = name.strip().lower()
    aliases = {
        "open": "empty",
        "simple": "empty",
        "random": "cluttered",
        "obstacles": "cluttered",
        "aisles": "corridor",
        "warehouse_a": "warehouse",
    }
    key = aliases.get(key, key)
    if key == "empty":
        world = make_empty_world(12.0, 8.0, 0.5)
    elif key == "warehouse":
        world = make_warehouse_world()
    elif key == "cluttered":
        world = _cluttered_world(seed)
    elif key == "corridor":
        world = _corridor_world(seed)
    else:
        available = ", ".join(SCENARIO_NAMES)
        raise ValueError(f"Unknown scenario '{name}'. Available scenarios: {available}.")

    starts, goals = _pick_starts_and_goals(world, seed, n_agents=2)
    tasks = tuple(
        Task(id=f"t{i}", goal=goals[f"ant_{i}"], instruction=f"navigate ant_{i}")
        for i in range(len(goals))
    )
    return Scenario(name=key, world=world, starts=starts, goals=goals, tasks=tasks)


__all__ = ["SCENARIO_NAMES", "Scenario", "get_scenario"]
