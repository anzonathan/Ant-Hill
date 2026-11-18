#!/usr/bin/env python3
"""Demo: Load LeKiwi URDF in MuJoCo and visualize.

Usage:
    1. Place your URDF at: assets/lekiwi/lekiwi.urdf
       (with any mesh files in the same directory)

    2. Run:
       uv run python examples/mujoco_lekiwi_demo.py

    3. Or convert URDF to MJCF first (optional, for faster loading):
       python -c "
       import mujoco
       m = mujoco.MjModel.from_xml_path('assets/lekiwi/lekiwi.urdf')
       mujoco.mj_saveLastXML('assets/lekiwi/lekiwi.xml', m)
       "
"""

from __future__ import annotations

import time

from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available
from anthill.core.types import BodyCommand, Pose
from anthill.embodiments.lekiwi import make_lekiwi
from anthill.worlds.builder import make_empty_world


def main() -> None:
    if not is_mujoco_available():
        print("MuJoCo not installed. Run: uv sync --extra mujoco")
        return

    # Create world
    world = make_empty_world(width=6.0, height=6.0, resolution=0.25)

    # Create LeKiwi embodiment (looks for assets/lekiwi/lekiwi.urdf or .xml)
    lekiwi = make_lekiwi(asset_dir="assets/lekiwi")

    # Create MuJoCo backend with visualization
    backend = MuJoCoBackend(headless=False)
    backend.reset(world)

    # Spawn robot at center
    backend.spawn(lekiwi, "lekiwi_0", Pose(x=3.0, y=3.0, theta=0.0))

    print("MuJoCo viewer opened. Close window or Ctrl+C to exit.")
    print("Robot will spin in place.")

    dt = 0.02
    try:
        for step in range(2000):
            # Simple spinning motion
            cmd = BodyCommand(vx=0.0, vy=0.0, wz=0.5)
            backend.step({"lekiwi_0": cmd}, dt)
            backend.render()
            time.sleep(dt)

            if step % 100 == 0:
                state = backend.get_state("lekiwi_0")
                print(f"Step {step}: x={state.pose.x:.2f} y={state.pose.y:.2f} theta={state.pose.theta:.2f}")

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        backend.close()


if __name__ == "__main__":
    main()
