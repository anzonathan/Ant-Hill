"""Milestone 3 tests: A* planner, NavigateSkill, world builders/editor, and CLI."""

from __future__ import annotations

import math

import numpy as np

from anthill import Ant, AntState, GridWorld, Pose
from anthill.cli import build_parser
from anthill.planning.astar import plan as plan_astar
from anthill.run import RunConfig, run_swarm
from anthill.skills.navigate import NavigateSkill
from anthill.worlds.builder import (
    add_random_obstacles,
    add_wall,
    load_world,
    make_empty_world,
    save_world,
    world_to_dict,
)
from anthill.worlds.grid import RectObstacle


def _empty(res: float = 1.0, n: int = 5) -> GridWorld:
    return GridWorld(width=n, height=n, resolution=res)


def test_astar_diagonal_optimal_path() -> None:
    world = _empty()
    paths = plan_astar(world, {"a": (0.5, 0.5)}, {"a": (4.5, 4.5)}, footprint_radius=0.0)
    path = paths["a"]
    assert len(path) >= 2
    assert path[0] == (0.5, 0.5)
    assert path[-1] == (4.5, 4.5)
    # Straight diagonal: 5 waypoints for a 4-cell diagonal.
    assert len(path) == 5


def test_astar_detours_around_obstacle() -> None:
    world = _empty()
    world.rects.append(RectObstacle(x_min=2.0, y_min=0.0, x_max=3.0, y_max=4.0, name="block"))
    paths = plan_astar(world, {"a": (0.5, 2.5)}, {"a": (4.5, 2.5)}, footprint_radius=0.0)
    path = paths["a"]
    assert path[0] == (0.5, 2.5)
    assert path[-1] == (4.5, 2.5)
    # Path must not pass through the blocking rect cells.
    for x, y in path:
        assert not (2.0 <= x < 3.0 and 0.0 <= y < 4.0)


def test_astar_footprint_inflation_blocks_narrow_gap() -> None:
    # 1-cell tall corridor at row 2 between top (y>=3) and bottom (y<=2) walls.
    world = GridWorld(width=5.0, height=5.0, resolution=1.0)
    world.rects.append(RectObstacle(x_min=0.0, y_min=3.0, x_max=5.0, y_max=5.0, name="top"))
    world.rects.append(RectObstacle(x_min=0.0, y_min=0.0, x_max=5.0, y_max=2.0, name="bottom"))

    start = (0.5, 2.5)
    goal = (4.5, 2.5)
    narrow = plan_astar(world, {"a": start}, {"a": goal}, footprint_radius=0.2)
    assert narrow["a"]  # Small robot fits through the corridor.

    wide = plan_astar(world, {"a": start}, {"a": goal}, footprint_radius=0.6)
    assert wide["a"] == []  # Inflated footprint blocks the corridor.


def test_astar_unreachable_goal_returns_empty() -> None:
    world = _empty()
    world.rects.append(RectObstacle(x_min=0.0, y_min=0.0, x_max=5.0, y_max=5.0, name="seal"))
    paths = plan_astar(world, {"a": (0.5, 0.5)}, {"a": (4.5, 4.5)}, footprint_radius=0.0)
    assert paths["a"] == []


def test_navigate_skill_holonomic_reaches_goal() -> None:
    from anthill import DriveType, Embodiment, Observation

    world = _empty()
    emb = Embodiment(
        name="pt",
        drive=DriveType.HOLONOMIC,
        max_linear_speed=1.0,
        max_angular_speed=3.0,
    )
    ant = Ant(name="ant_0", embodiment=emb, state=AntState(name="ant_0", pose=Pose(0.5, 0.5, 0.0)))
    skill = NavigateSkill(world=world, planner=plan_astar, goal_tol=0.2)
    skill.start(ant, (4.5, 4.5))

    obs = Observation(ranges=np.zeros(4), ray_angles=np.zeros(4), max_range=1.0)
    for _ in range(400):
        if skill.done():
            break
        cmd = skill.step(ant, obs)
        # Body-frame -> world-frame integration matching sim2d kinematics (dt = 0.1s).
        theta = ant.state.pose.theta
        world_vx = cmd.vx * math.cos(theta) - cmd.vy * math.sin(theta)
        world_vy = cmd.vx * math.sin(theta) + cmd.vy * math.cos(theta)
        ant.state.pose = Pose(
            x=ant.state.pose.x + world_vx * 0.1,
            y=ant.state.pose.y + world_vy * 0.1,
            theta=theta + cmd.wz * 0.1,
        )

    assert skill.done()
    assert skill.success()
    assert math.hypot(ant.state.pose.x - 4.5, ant.state.pose.y - 4.5) <= 0.2 + 1e-6


def test_navigate_skill_diff_drive_reaches_goal() -> None:
    from anthill import DriveType, Embodiment, Observation

    emb = Embodiment(
        name="dd",
        drive=DriveType.DIFF,
        max_linear_speed=1.0,
        max_angular_speed=3.0,
        wheel_radius=0.05,
        wheel_base=0.2,
    )
    ant = Ant(name="ant_1", embodiment=emb, state=AntState(name="ant_1", pose=Pose(0.5, 0.5, 0.0)))
    skill = NavigateSkill(world=None, goal_tol=0.2)
    skill.start(ant, (4.5, 4.5))
    obs = Observation(ranges=np.zeros(4), ray_angles=np.zeros(4), max_range=1.0)

    for _ in range(800):
        if skill.done():
            break
        cmd = skill.step(ant, obs)
        assert cmd.vy == 0.0  # Diff drive never commands lateral velocity.
        theta = ant.state.pose.theta
        ant.state.pose = Pose(
            x=ant.state.pose.x + cmd.vx * math.cos(theta) * 0.1,
            y=ant.state.pose.y + cmd.vx * math.sin(theta) * 0.1,
            theta=theta + cmd.wz * 0.1,
        )
    assert skill.success()


def test_world_builder_and_serialization(tmp_path) -> None:
    world = make_empty_world(10.0, 6.0, 0.5)
    add_wall(world, 1.0, 1.0, 4.0, 1.0, thickness=0.2)
    add_random_obstacles(world, n=4, seed=3)

    assert len(world.rects) >= 1
    assert len(world.circles) + len(world.rects) >= 5
    for c in world.circles:
        assert 0.0 <= c.x <= world.width and 0.0 <= c.y <= world.height
    for r in world.rects:
        assert 0.0 <= r.x_min < r.x_max <= world.width
        assert 0.0 <= r.y_min < r.y_max <= world.height

    out = save_world(world, tmp_path / "world.json")
    loaded = load_world(out)
    assert world_to_dict(world) == world_to_dict(loaded)


def test_run_swarm_single_agent() -> None:
    cfg = RunConfig(agents=1, width=8.0, height=6.0, resolution=0.25, steps=2000, seed=7)
    summary = run_swarm(cfg)
    assert summary["agents"] == 1
    assert summary["successes"] == 1
    assert summary["success_rate"] == 1.0


def test_run_swarm_multi_agent_runs() -> None:
    cfg = RunConfig(agents=4, width=8.0, height=6.0, resolution=0.25, steps=3000, seed=7)
    summary = run_swarm(cfg)
    assert summary["agents"] == 4
    assert summary["steps"] > 0
    assert 1 <= summary["successes"] <= 4


def test_cli_run_parser() -> None:
    parser = build_parser()
    args = parser.parse_args(
        ["run", "--agents", "6", "--grid", "10", "5", "--random-obstacles", "8", "--seed", "1"]
    )
    assert args.command == "run"
    assert args.agents == 6
    assert args.grid == [10.0, 5.0]
    assert args.random_obstacles == 8
