"""Eight-robot colony demo with task claims and metrics (Milestone 4/8).

Run:
    uv run python examples/colony_demo.py
"""

from __future__ import annotations

from anthill import Colony, MockQueen, Task
from anthill.backends.sim2d import Sim2DBackend
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.planning.astar import plan
from anthill.worlds import make_warehouse_world

STARTS = [
    (1.0, 1.0),
    (1.0, 4.0),
    (1.0, 7.0),
    (1.0, 11.0),
    (15.0, 1.0),
    (15.0, 4.0),
    (15.0, 7.0),
    (15.0, 11.0),
]
GOALS = [
    (2.5, 3.5),
    (2.5, 8.5),
    (6.5, 3.5),
    (6.5, 8.5),
    (10.5, 3.5),
    (10.5, 8.5),
    (14.5, 3.5),
    (14.5, 8.5),
]


def main() -> None:
    world = make_warehouse_world()
    embodiment = make_kiwi_robot()
    backend = Sim2DBackend(headless=True, collision_mode="slide")
    backend.reset(world, seed=7)

    colony = Colony(
        backend=backend,
        trails=world.to_trails(inflation_radius=embodiment.footprint_radius),
        world=world,
        planner=plan,
    )
    for i, (x, y) in enumerate(STARTS):
        colony.add_ant(embodiment, f"ant_{i}", Pose(x, y, 0.0))

    tasks = [Task(id=f"t{i}", goal=goal) for i, goal in enumerate(GOALS)]
    metrics = colony.run(MockQueen("auction"), tasks, max_steps=4000)
    backend.close()

    print(
        f"completed={metrics.tasks_completed}/{metrics.tasks_total} "
        f"rate={metrics.success_rate:.0%} makespan={metrics.makespan:.1f}s "
        f"collisions={metrics.collisions} path={metrics.total_path_length:.1f}m"
    )


if __name__ == "__main__":
    main()
