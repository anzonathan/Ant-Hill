"""Benchmark runner comparing Planner x Queen combinations (Milestone 5)."""

from __future__ import annotations

import csv
import time
from dataclasses import replace
from typing import Any

from anthill.backends.sim2d import Sim2DBackend
from anthill.core.colony import Colony
from anthill.core.task import TaskStatus
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.eval.scenarios import SCENARIO_NAMES, get_scenario
from anthill.planning import aco, astar, cbs, prioritized, rrt_star
from anthill.queen.mock import MockQueen

PLANNERS: dict[str, Any] = {
    "astar": astar.plan,
    "rrt_star": rrt_star.plan,
    "prioritized": prioritized.plan,
    "cbs": cbs.plan,
    "aco": aco.plan,
}

QUEEN_STRATEGIES: tuple[str, ...] = ("nearest_free", "round_robin", "auction")

CSV_FIELDS: tuple[str, ...] = (
    "scenario",
    "planner",
    "queen",
    "agents",
    "tasks_total",
    "tasks_completed",
    "success_rate",
    "collisions",
    "makespan",
    "total_path_length",
    "planning_time_sec",
    "steps",
)


def _run_once(
    scenario_name: str,
    planner_name: str,
    planner: Any,
    queen_name: str,
    seed: int,
) -> dict[str, Any]:
    scenario = get_scenario(scenario_name, seed=seed)
    embodiment = make_kiwi_robot()
    backend = Sim2DBackend(headless=True, collision_mode="slide")
    backend.reset(scenario.world, seed=seed)
    colony = Colony(
        backend=backend,
        trails=scenario.world.to_trails(inflation_radius=embodiment.footprint_radius),
        world=scenario.world,
        planner=planner,
    )
    for name, (x, y) in scenario.starts.items():
        colony.add_ant(embodiment, name, Pose(x, y, 0.0))

    tasks = [
        replace(task, status=TaskStatus.PENDING, assigned_to=None)
        for task in scenario.tasks
    ]

    start = time.perf_counter()
    metrics = colony.run(MockQueen(queen_name), tasks, max_steps=1200)  # type: ignore[arg-type]
    elapsed = time.perf_counter() - start
    backend.close()

    return {
        "scenario": scenario_name,
        "planner": planner_name,
        "queen": queen_name,
        "agents": len(scenario.starts),
        "tasks_total": metrics.tasks_total,
        "tasks_completed": metrics.tasks_completed,
        "success_rate": metrics.success_rate,
        "collisions": metrics.collisions,
        "makespan": metrics.makespan,
        "total_path_length": metrics.total_path_length,
        "planning_time_sec": metrics.planning_time_sec + elapsed,
        "steps": metrics.total_steps,
    }


def run_benchmarks(
    output_csv: str | None = None,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Run evaluation suite across scenarios, planners, and Queens."""
    results: list[dict[str, Any]] = []
    for scenario_name in SCENARIO_NAMES:
        for planner_name, planner in PLANNERS.items():
            for queen_name in QUEEN_STRATEGIES:
                try:
                    row = _run_once(
                        scenario_name,
                        planner_name,
                        planner,
                        queen_name,
                        seed=seed,
                    )
                except Exception as exc:  # noqa: BLE001 - benchmark records failures
                    row = {
                        "scenario": scenario_name,
                        "planner": planner_name,
                        "queen": queen_name,
                        "agents": 0,
                        "tasks_total": 0,
                        "tasks_completed": 0,
                        "success_rate": 0.0,
                        "collisions": 0,
                        "makespan": 0.0,
                        "total_path_length": 0.0,
                        "planning_time_sec": 0.0,
                        "steps": 0,
                        "error": str(exc),
                    }
                results.append(row)

    if output_csv is not None:
        fieldnames = list(CSV_FIELDS)
        if any("error" in row for row in results):
            fieldnames.append("error")
        with open(output_csv, "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(results)

    return results


__all__ = ["CSV_FIELDS", "PLANNERS", "QUEEN_STRATEGIES", "run_benchmarks"]
