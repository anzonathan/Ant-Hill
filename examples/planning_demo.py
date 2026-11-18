"""Compare A*, RRT*, prioritized, CBS, and ACO planners on one scenario.

Run:
    uv run python examples/planning_demo.py
"""

from __future__ import annotations

import time

from anthill.eval.scenarios import get_scenario
from anthill.planning import aco, astar, cbs, prioritized, rrt_star

PLANNERS = {
    "astar": astar.plan,
    "rrt_star": rrt_star.plan,
    "prioritized": prioritized.plan,
    "cbs": cbs.plan,
    "aco": aco.plan,
}


def main() -> None:
    scenario = get_scenario("cluttered", seed=42)
    print(f"scenario={scenario.name} agents={len(scenario.starts)}")

    for name, planner in PLANNERS.items():
        start = time.perf_counter()
        if name in ("rrt_star", "aco"):
            paths = planner(scenario.world, scenario.starts, scenario.goals, 0.18, seed=42)
        else:
            paths = planner(scenario.world, scenario.starts, scenario.goals, 0.18)
        elapsed = time.perf_counter() - start
        solved = sum(1 for path in paths.values() if path)
        length = sum(
            sum(
                ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                for (x0, y0), (x1, y1) in zip(path, path[1:], strict=False)
            )
            for path in paths.values()
        )
        print(
            f"{name:>12}: solved={solved}/{len(paths)} "
            f"length={length:5.1f}m time={elapsed * 1000:6.1f}ms"
        )


if __name__ == "__main__":
    main()
