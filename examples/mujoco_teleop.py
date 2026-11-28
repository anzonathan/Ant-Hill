#!/usr/bin/env python3
"""Drive robots in MuJoCo with the keyboard.

Usage (macOS needs mjpython for the viewer window; Linux and Windows use plain python):

    uv run mjpython examples/mujoco_teleop.py                 # macOS, 2 LeKiwi robots
    uv run python examples/mujoco_teleop.py                   # Linux / Windows
    uv run mjpython examples/mujoco_teleop.py --robots 3
    uv run mjpython examples/mujoco_teleop.py --embodiment point

Click the MuJoCo window, then:

    W / ↑, S / ↓    faster forward / backward     (each press = 25 % of top speed)
    A / D           sideways left / right (turns robots that cannot strafe)
    Q / ←, E / →    turn left / right
    Space           stop
    Tab, 1–9        pick the robot to drive

MuJoCo's viewer reports key presses only (no releases), so a press changes the speed
and the robot keeps it until you press again or hit Space. The same key layout drives
robots in the web app (Drive tab), where keys act while held.
"""

from __future__ import annotations

import argparse
import time

from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available
from anthill.control.teleop import PressTeleop
from anthill.core.embodiment import Embodiment
from anthill.core.types import Pose
from anthill.embodiments import make_point_robot
from anthill.embodiments.lekiwi import make_lekiwi
from anthill.worlds.builder import make_empty_world


def _embodiment(kind: str) -> Embodiment:
    if kind == "lekiwi":
        return make_lekiwi(asset_dir="assets/lekiwi")
    return make_point_robot()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--robots", type=int, default=2, help="number of robots (1-9)")
    parser.add_argument("--embodiment", choices=["lekiwi", "point"], default="lekiwi")
    parser.add_argument("--size", type=float, default=6.0, help="world width and height, m")
    args = parser.parse_args()
    if not is_mujoco_available():
        print("MuJoCo not installed. Run: uv sync --extra mujoco")
        return
    n = max(1, min(9, args.robots))

    world = make_empty_world(width=args.size, height=args.size, resolution=0.25)
    names = [f"robot_{i}" for i in range(n)]
    teleop = PressTeleop(names)
    backend = MuJoCoBackend(headless=False, key_callback=teleop.on_key)
    backend.reset(world)
    embodiments: dict[str, Embodiment] = {}
    for i, name in enumerate(names):
        emb = _embodiment(args.embodiment)
        x = (i + 1) * args.size / (n + 1)
        backend.spawn(emb, name, Pose(x=x, y=args.size / 2, theta=1.5708))
        embodiments[name] = emb

    print(__doc__.split("Click the MuJoCo window, then:")[1].split("MuJoCo's viewer")[0])
    dt = 0.02
    last_status = ""
    try:
        while True:
            backend.step(teleop.commands(embodiments), dt)
            backend.render()
            if backend.viewer is not None and hasattr(backend.viewer, "is_running"):
                if not backend.viewer.is_running():
                    break
            status = teleop.status()
            if status != last_status:
                print(status)
                last_status = status
            time.sleep(dt)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        backend.close()


if __name__ == "__main__":
    main()
