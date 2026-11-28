"""RL navigation benchmark: obstacle schedules, scenarios, env, reward, baselines, evaluation."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

gym = pytest.importorskip("gymnasium")

from anthill.backends.sim2d import Sim2DBackend  # noqa: E402
from anthill.core.types import BodyCommand, Pose  # noqa: E402
from anthill.embodiments import make_point_robot  # noqa: E402
from anthill.rl.dynamics import Door, ObstacleSchedule, Patrol, RandomWalk, Timed  # noqa: E402
from anthill.rl.evaluate import evaluate, run_episode, summarize, to_markdown, write_results  # noqa: E402
from anthill.rl.geodesic import GeodesicField, distance_field  # noqa: E402
from anthill.rl.nav_env import AnthillNavEnv, RewardConfig  # noqa: E402
from anthill.rl.policies import CallablePolicy, make_policy  # noqa: E402
from anthill.rl.scenarios import LEVELS, TEST_SEED_START, held_out_seeds, make_scenario  # noqa: E402
from anthill.worlds.builder import make_empty_world  # noqa: E402
from anthill.worlds.grid import CircleObstacle, RectObstacle  # noqa: E402


# -- obstacle schedules ---------------------------------------------------------
def test_patrol_ping_pongs_along_its_route() -> None:
    p = Patrol(points=((0.0, 0.0), (2.0, 0.0)), radius=0.2, speed=1.0)
    assert (p.at(0.0).x, p.at(1.0).x, p.at(2.0).x, p.at(3.0).x, p.at(4.0).x) == (0, 1, 2, 1, 0)


def test_door_timed_and_random_walk_are_pure_functions_of_time() -> None:
    rect = RectObstacle(0, 0, 1, 1, name="door")
    door = Door(rect=rect, closed_s=2.0, open_s=3.0)
    assert door.at(1.0) is rect and door.at(2.5) is None and door.at(5.5) is rect
    popup = Timed(CircleObstacle(1, 1, 0.3), appear_s=2.0, vanish_s=4.0)
    assert [popup.at(t) is not None for t in (1.0, 2.0, 3.9, 4.0)] == [False, True, True, False]
    a = RandomWalk(box=(0, 0, 5, 5), radius=0.2, speed=0.5, seed=7)
    b = RandomWalk(box=(0, 0, 5, 5), radius=0.2, speed=0.5, seed=7)
    assert a.at(12.3) == b.at(12.3)
    walker = a.at(12.3)
    assert 0 <= walker.x <= 5 and 0 <= walker.y <= 5


def test_schedule_route_map_leaves_out_movers() -> None:
    sched = ObstacleSchedule(
        static=make_empty_world(6, 4, 0.25),
        dynamic=[
            Patrol(points=((1.0, 1.0), (3.0, 1.0)), radius=0.2, speed=0.5),
            Timed(CircleObstacle(4, 2, 0.3, name="popup"), appear_s=1.0),
        ],
    )
    assert len(sched.world_at(2.0).circles) == 2
    assert [c.name for c in sched.world_at(2.0, moving=False).circles] == ["popup"]
    assert sched.signature(2.0, moving=False) == sched.signature(3.0, moving=False)
    assert sched.signature(2.0) != sched.signature(3.0)


def test_sim2d_update_obstacles_applies_mid_episode() -> None:
    world = make_empty_world(6, 4, 0.25)
    backend = Sim2DBackend(collision_mode="stop")
    backend.reset(world)
    backend.spawn(make_point_robot(), "r", Pose(1.0, 2.0, 0.0))
    world.circles.append(CircleObstacle(1.6, 2.0, 0.3, name="new"))
    backend.update_obstacles(world)
    for _ in range(50):
        backend.step({"r": BodyCommand(vx=0.5)}, 0.02)
    assert backend.get_state("r").pose.x < 1.2  # blocked by the obstacle added after reset
    assert backend.get_observation("r").ranges[0] < 0.5


# -- geodesic field -------------------------------------------------------------
def test_geodesic_goes_around_walls() -> None:
    occ = np.zeros((5, 5), bool)
    occ[0:4, 2] = True  # wall with a gap at the top row
    dist = distance_field(occ, (0, 4), resolution=1.0)
    assert dist[0, 4] == 0.0
    assert dist[0, 0] > 4.0  # straight line is 4; must detour through row 4
    occ[4, 2] = True
    assert math.isinf(distance_field(occ, (0, 4), resolution=1.0)[0, 0])


def test_geodesic_field_rebuilds_only_on_change() -> None:
    world = make_empty_world(6, 4, 0.25)
    field = GeodesicField(goal=(5.0, 2.0), footprint=0.15)
    assert field.update(world) and not field.update(world)
    assert field.distance_at(1.0, 2.0) == pytest.approx(4.0, abs=0.3)
    world.rects.append(RectObstacle(2.9, 0.0, 3.1, 4.0, name="wall"))
    assert field.update(world) and math.isinf(field.distance_at(1.0, 2.0))


# -- scenarios --------------------------------------------------------------------
@pytest.mark.parametrize("level", LEVELS)
def test_scenarios_are_deterministic_and_solvable(level: str) -> None:
    a, b = make_scenario(level, 3), make_scenario(level, 3)
    assert (a.start, a.goal, a.shortest) == (b.start, b.goal, b.shortest)
    assert a.schedule.signature(9.7) == b.schedule.signature(9.7)
    assert a.shortest >= 6.0 and math.isfinite(a.shortest)
    if level in ("doors", "hard", "ood"):
        assert a.schedule.kinds.count("door") == 2
        assert (a.start[0] - 6.0) * (a.goal[0] - 6.0) < 0  # opposite sides of the wall
    assert make_scenario(level, 4).start != a.start


def test_test_seeds_are_held_out() -> None:
    assert held_out_seeds(3) == [TEST_SEED_START, TEST_SEED_START + 1, TEST_SEED_START + 2]
    env = AnthillNavEnv(levels=("static",))
    for s in range(5):
        _, info = env.reset(seed=s)
        assert info["scenario_seed"] < TEST_SEED_START


# -- environment ------------------------------------------------------------------
def test_env_passes_gymnasium_checker() -> None:
    from gymnasium.utils.env_checker import check_env

    with pytest.warns(UserWarning):  # no spec when built directly; harmless
        check_env(AnthillNavEnv(render_mode="rgb_array"))
    env = gym.make("Anthill/DynamicNav-v0")
    obs, _ = env.reset(seed=0)
    assert env.observation_space.contains(obs)


def test_env_is_reproducible_for_a_scenario() -> None:
    def rollout() -> list[tuple[float, float, float]]:
        env = AnthillNavEnv()
        env.reset(options={"level": "movers", "scenario_seed": 11})
        rng = np.random.default_rng(1)
        return [env.step(rng.uniform(-1, 1, 3))[4]["pose"] for _ in range(40)]

    assert rollout() == rollout()


def test_reward_rewards_geodesic_progress_and_success() -> None:
    env = AnthillNavEnv(reward=RewardConfig(time=0.0))
    obs, info = env.reset(options={"level": "static", "scenario_seed": TEST_SEED_START})
    policy = make_policy("astar")
    policy.reset(info)
    start_d, total = info["geodesic"], 0.0
    while True:
        obs, r, term, trunc, info = env.step(policy.act(obs, info))
        total += r
        if term or trunc:
            break
    assert term and info["success"]
    # progress terms sum to roughly the geodesic distance covered, plus the bonus
    assert total == pytest.approx(start_d + 10.0, abs=1.0)


def test_obstacle_appearing_on_the_robot_does_not_trap_it() -> None:
    env = AnthillNavEnv()
    env.reset(options={"level": "static", "scenario_seed": 1})
    assert env.world is not None and env.scenario is not None
    x, y, _ = env._info(False, False)["pose"]
    env.scenario.schedule.dynamic.append(Timed(CircleObstacle(x, y, 0.3, name="drop"), 0.05))
    _, _, _, _, info = env.step(np.zeros(3))
    assert info["collided"] and info["collisions"] == 1
    assert not env.world.check_disc_obstacle_collisions(*info["pose"][:2], 0.15)


def test_render_is_an_rgb_image() -> None:
    env = AnthillNavEnv(render_mode="rgb_array")
    env.reset(options={"level": "doors", "scenario_seed": 2})
    img = env.render()
    assert img is not None and img.shape == (128, 192, 3) and img.dtype == np.uint8


# -- policies and evaluation --------------------------------------------------------
def test_astar_solves_static_and_straight_line_needs_no_map() -> None:
    env = AnthillNavEnv()
    astar = run_episode(env, make_policy("astar"), "static", TEST_SEED_START)
    assert astar.success and astar.collisions == 0 and 0.7 < astar.spl <= 1.0
    straight = make_policy("straight")
    obs, info = env.reset(options={"level": "static", "scenario_seed": TEST_SEED_START})
    straight.reset(info)
    assert np.abs(straight.act(obs, {})).max() > 0  # uses obs only


def test_callable_policy_wraps_any_function_and_clips() -> None:
    policy = CallablePolicy(lambda obs: [5.0, -5.0, 0.0], name="model")
    obs, info = AnthillNavEnv().reset(options={"level": "static", "scenario_seed": 0})
    assert list(policy.act(obs, info)) == [1.0, -1.0, 0.0]
    with pytest.raises(ValueError, match="unknown planner"):
        make_policy("dijkstra")


def test_evaluation_is_deterministic_and_writes_reports(tmp_path: Path) -> None:
    seeds = [TEST_SEED_START, TEST_SEED_START + 1]
    a = evaluate(["astar", "straight"], ["static"], seeds)
    b = evaluate(["astar", "straight"], ["static"], seeds)
    strip = [(r.policy, r.seed, r.success, r.spl, r.collisions, r.time_s) for r in a]
    assert strip == [(r.policy, r.seed, r.success, r.spl, r.collisions, r.time_s) for r in b]
    rows = summarize(a)
    assert [(r["policy"], r["episodes"]) for r in rows] == [("astar", 2), ("straight", 2)]
    assert rows[0]["success"] == 1.0 and rows[0]["success_lo"] < 1.0
    assert "| astar | static | 2 |" in to_markdown(rows)
    paths = write_results(a, tmp_path)
    assert len(json.loads(paths["summary_json"].read_text())) == 2
    assert paths["episodes"].read_text().count("\n") == 5  # header + 4 episodes
