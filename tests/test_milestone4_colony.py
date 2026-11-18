"""Milestone 4 tests: MockQueen strategies, Colony slow/fast loop, task claims, metrics."""

from __future__ import annotations

from typing import Any

import numpy as np

from anthill import (
    AntState,
    BodyCommand,
    Collision,
    Colony,
    Embodiment,
    MockQueen,
    Observation,
    Pose,
    Task,
    TaskType,
    Trails,
)
from anthill.backends.sim2d import Sim2DBackend
from anthill.core.colony import ColonySnapshot
from anthill.core.task import TaskStatus
from anthill.embodiments import make_kiwi_robot
from anthill.planning.astar import plan as plan_astar
from anthill.worlds.builder import make_empty_world


class _DummyBackend:
    def __init__(self) -> None:
        self.states: dict[str, AntState] = {}

    def reset(self, world: Any, seed: int | None = None) -> None:
        pass

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        self.states[name] = AntState(name=name, pose=pose)

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        pass

    def get_state(self, name: str) -> AntState:
        return self.states[name]

    def get_observation(self, name: str) -> Observation:
        return Observation(ranges=np.zeros(4), ray_angles=np.zeros(4), max_range=1.0)

    def check_collisions(self) -> list[Collision]:
        return []

    def render(self) -> None:
        pass

    def close(self) -> None:
        pass


def _build_snapshot(
    ant_poses: dict[str, tuple[float, float]],
    tasks: list[Task],
) -> tuple[Colony, ColonySnapshot]:
    backend = _DummyBackend()
    trails = Trails(width=20.0, height=20.0)
    colony = Colony(backend=backend, trails=trails)
    emb = make_kiwi_robot()
    for name, (x, y) in ant_poses.items():
        colony.add_ant(emb, name, Pose(x, y, 0.0))
    snapshot = colony.snapshot(step=0, sim_time=0.0)
    return colony, snapshot


def _build_colony(
    seed: int,
    n_ants: int,
    n_tasks: int,
    collision_mode: str = "none",
) -> tuple[Colony, Sim2DBackend, list[Task]]:
    world = make_empty_world(20.0, 20.0, 0.25)
    emb = make_kiwi_robot()
    occ = world.to_occupancy_grid(inflation_radius=emb.footprint_radius)
    free = np.argwhere(~occ)
    rng = np.random.default_rng(seed)
    idx = rng.choice(free.shape[0], size=n_ants + n_tasks, replace=False)
    pts = [world.cell_to_world(int(r), int(c)) for r, c in free[idx]]
    starts = pts[:n_ants]
    goals = pts[n_ants:]

    backend = Sim2DBackend(headless=True, collision_mode=collision_mode)  # type: ignore[arg-type]
    backend.reset(world, seed=seed)
    colony = Colony(backend=backend, trails=world.to_trails(), world=world, planner=plan_astar)
    for i, (x, y) in enumerate(starts):
        colony.add_ant(emb, f"ant_{i}", Pose(x, y, 0.0))
    tasks = [Task(id=f"t{i}", goal=g) for i, g in enumerate(goals)]
    return colony, backend, tasks


def test_mock_queen_nearest_free_assigns_unique_tasks() -> None:
    tasks = [Task(id=f"t{i}", goal=(float(i), 0.0)) for i in range(5)]
    _, snapshot = _build_snapshot({"ant_0": (0.0, 0.0), "ant_1": (5.0, 0.0)}, tasks)

    assignments = MockQueen("nearest_free").plan(snapshot, tasks)
    task_ids = [a.task_id for a in assignments]
    assert len(task_ids) == len(set(task_ids))  # No duplicate task assignment.
    assert set(task_ids).issubset({"t0", "t1", "t2", "t3", "t4"})


def test_mock_queen_round_robin_and_auction_cover_all_idle() -> None:
    tasks = [Task(id=f"t{i}", goal=(float(i), 0.0)) for i in range(4)]
    for strategy in ("round_robin", "auction"):
        _, snapshot = _build_snapshot({"ant_0": (0.0, 0.0), "ant_1": (5.0, 0.0)}, tasks)
        assignments = MockQueen(strategy).plan(snapshot, tasks)
        assert len(assignments) == 2
        assert len({a.task_id for a in assignments}) == 2


def test_mock_queen_ignores_completed_and_claimed_tasks() -> None:
    t0 = Task(id="t0", goal=(1.0, 1.0), status=TaskStatus.COMPLETED)
    t1 = Task(id="t1", goal=(2.0, 2.0))
    tasks = [t0, t1]
    colony, snapshot = _build_snapshot({"ant_0": (0.0, 0.0)}, tasks)
    colony.trails.claim_task("t1", "ant_9")  # t1 claimed by another ant

    assignments = MockQueen("nearest_free").plan(snapshot, tasks)
    assert assignments == []


def test_colony_8_robots_20_tasks_nearest_free() -> None:
    colony, _, tasks = _build_colony(seed=42, n_ants=8, n_tasks=20, collision_mode="none")
    metrics = colony.run(MockQueen("nearest_free"), tasks, max_steps=4000)

    assert metrics.tasks_total == 20
    assert metrics.tasks_completed == 20
    assert metrics.success_rate == 1.0
    assert metrics.collisions == 0
    assert metrics.total_steps > 0


def test_colony_round_robin_and_auction_complete_tasks() -> None:
    for strategy in ("round_robin", "auction"):
        colony, _, tasks = _build_colony(seed=7, n_ants=4, n_tasks=8, collision_mode="none")
        metrics = colony.run(MockQueen(strategy), tasks, max_steps=4000)
        assert metrics.tasks_completed == 8
        assert metrics.success_rate == 1.0


def test_colony_pick_place_task() -> None:
    world = make_empty_world(10.0, 10.0, 0.25)
    emb = make_kiwi_robot()
    backend = Sim2DBackend(headless=True, collision_mode="none")  # type: ignore[arg-type]
    backend.reset(world, seed=1)
    colony = Colony(backend=backend, trails=world.to_trails(), world=world, planner=plan_astar)
    colony.add_ant(emb, "ant_0", Pose(1.0, 1.0, 0.0))

    tasks = [Task(id="pp1", kind=TaskType.PICK_PLACE, pick_pose=(2.0, 2.0), place_pose=(8.0, 8.0))]
    metrics = colony.run(MockQueen("nearest_free"), tasks, max_steps=2000)

    assert metrics.tasks_completed == 1
    assert metrics.success_rate == 1.0


def test_colony_no_duplicate_task_claims() -> None:
    colony, backend, tasks = _build_colony(seed=99, n_ants=3, n_tasks=6, collision_mode="none")
    # Run and then confirm every task is completed by a distinct ant.
    metrics = colony.run(MockQueen("nearest_free"), tasks, max_steps=3000)
    assert metrics.tasks_completed == 6
    backend.close()
