"""Milestone 5 tests: RRT*, prioritized, CBS, ACO, scenarios, and benchmarks."""

from __future__ import annotations

from pathlib import Path

from anthill.eval.scenarios import get_scenario
from anthill.planning import aco, cbs, prioritized, rrt_star
from anthill.worlds.builder import make_empty_world
from anthill.worlds.grid import RectObstacle


def _crossing_world():
    world = make_empty_world(10.0, 10.0, 0.5)
    world.rects.append(RectObstacle(x_min=4.0, y_min=0.0, x_max=6.0, y_max=7.0, name="wall"))
    return world


def _assert_endpoints(paths, starts, goals) -> None:
    for name in starts:
        assert paths[name]
        assert paths[name][0] == starts[name]
        assert paths[name][-1] == goals[name]


def test_rrt_star_returns_collision_free_paths() -> None:
    world = _crossing_world()
    starts = {"a": (1.0, 1.0), "b": (1.0, 8.0)}
    goals = {"a": (8.0, 8.0), "b": (8.0, 1.0)}
    paths = rrt_star.plan(world, starts, goals, footprint_radius=0.15, seed=42)
    _assert_endpoints(paths, starts, goals)
    for path in paths.values():
        for x, y in path:
            assert not (4.0 <= x <= 6.0 and y <= 7.0)


def test_prioritized_and_cbs_paths_are_deconflicted() -> None:
    world = make_empty_world(8.0, 8.0, 0.5)
    starts = {"a": (1.0, 1.0), "b": (7.0, 7.0)}
    goals = {"a": (7.0, 7.0), "b": (1.0, 1.0)}
    for planner in (prioritized.plan, cbs.plan):
        paths = planner(world, starts, goals, footprint_radius=0.15)
        _assert_endpoints(paths, starts, goals)
        cells = {
            name: [world.world_to_cell(x, y) for x, y in path]
            for name, path in paths.items()
        }
        horizon = min(len(cells["a"]), len(cells["b"]))
        for t in range(horizon):
            assert cells["a"][t] != cells["b"][t]


def test_aco_returns_path_and_respects_obstacle() -> None:
    world = _crossing_world()
    starts = {"a": (1.0, 1.0)}
    goals = {"a": (8.0, 8.0)}
    paths = aco.plan(world, starts, goals, footprint_radius=0.15, seed=7)
    _assert_endpoints(paths, starts, goals)
    for x, y in paths["a"]:
        assert not (4.0 <= x <= 6.0 and y <= 7.0)


def test_scenarios_are_deterministic() -> None:
    for name in ("empty", "warehouse", "cluttered", "corridor"):
        first = get_scenario(name, seed=11)
        second = get_scenario(name, seed=11)
        assert first.starts == second.starts
        assert first.goals == second.goals
        assert len(first.tasks) == len(first.starts)
        assert first.world.width == second.world.width


def test_benchmark_runner_and_csv(monkeypatch, tmp_path: Path) -> None:
    import anthill.eval.benchmarks as benchmarks

    monkeypatch.setattr(benchmarks, "SCENARIO_NAMES", ("empty",))
    monkeypatch.setattr(benchmarks, "PLANNERS", {"astar": benchmarks.astar.plan})
    monkeypatch.setattr(benchmarks, "QUEEN_STRATEGIES", ("nearest_free",))
    out = tmp_path / "bench.csv"
    rows = benchmarks.run_benchmarks(output_csv=str(out))
    assert len(rows) == 1
    assert rows[0]["scenario"] == "empty"
    assert rows[0]["planner"] == "astar"
    assert out.exists() and out.read_text().startswith("scenario,")
