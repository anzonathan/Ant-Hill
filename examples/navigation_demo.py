"""Single and multi-agent navigation demo for Anthill (Milestone 3).

Run:
    uv run python examples/navigation_demo.py
"""

from __future__ import annotations

from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import make_empty_world

if __name__ == "__main__":
    # Single-robot demo on an empty 10x8 grid.
    summary = run_swarm(
        RunConfig(agents=1, width=10.0, height=8.0, resolution=0.25, seed=0),
        world=make_empty_world(10.0, 8.0),
    )
    print("single-robot:", summary)

    # Multi-robot demo with randomly generated obstacles, saving a GIF.
    summary = run_swarm(
        RunConfig(
            agents=6,
            width=16.0,
            height=10.0,
            random_obstacles=10,
            seed=1,
            gif="/tmp/anthill_navigation_demo.gif",
        )
    )
    print("multi-robot:", summary)
