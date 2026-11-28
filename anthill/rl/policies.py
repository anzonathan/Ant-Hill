"""One interface for every navigation method, plus the classical baselines.

A `NavPolicy` maps an observation (and the env's `info`) to an action, the same
`Box(-1, 1, (3,))` drive the environment takes:

    policy.reset(info)                 at the start of each episode
    action = policy.act(obs, info)     every control step (0.1 s)

Classical planners read the map from `info` (privileged information a learned policy
does not get); learned policies should use `obs` only. Everything here is evaluated
the same way by `anthill.rl.evaluate`.

Baselines:

- `PlannerPolicy("astar" | "rrt_star" | "aco")`: plan a path on the current map, follow
  it with pure pursuit (the same tracker as `NavigateSkill`), and replan when the map
  changes in a way that blocks the remaining path (`replan="blocked"`, default), on every
  change (`"change"`), or never (`"never"`, to measure what replanning is worth). When no
  path exists (a closed door on the only route) it waits and retries.
- `StraightLinePolicy`: drive straight at the goal (lower bound; no map).
- `RandomPolicy`: uniform random actions (sanity check).
- `CallablePolicy(fn)`: wrap any `fn(obs) -> action`, e.g. a trained Stable-Baselines3
  model (`lambda o: model.predict(o, deterministic=True)[0]`) or a VLA.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any, Protocol

import numpy as np

from anthill.planning import aco, astar, rrt_star
from anthill.worlds.grid import GridWorld

Path = list[tuple[float, float]]
PLANNERS: dict[str, Callable[..., dict[str, Path]]] = {
    "astar": astar.plan,
    "rrt_star": rrt_star.plan,
    "aco": aco.plan,
}
FOOTPRINT = 0.15
PLAN_MARGIN = 0.05  # extra clearance when planning, so pure pursuit does not graze corners


class NavPolicy(Protocol):
    name: str

    def reset(self, info: dict[str, Any]) -> None: ...

    def act(self, obs: dict[str, np.ndarray], info: dict[str, Any]) -> np.ndarray: ...


def _to_body(pose: tuple[float, float, float], vx_w: float, vy_w: float) -> tuple[float, float]:
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return c * vx_w + s * vy_w, -s * vx_w + c * vy_w


def _drive_towards(
    pose: tuple[float, float, float], target: tuple[float, float], speed: float, slow_within: float
) -> np.ndarray:
    """Holonomic go-to action: move toward `target` and turn to face it."""
    dx, dy = target[0] - pose[0], target[1] - pose[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-9:
        return np.zeros(3, np.float32)
    v = speed * min(1.0, dist / slow_within)
    fwd, left = _to_body(pose, v * dx / dist, v * dy / dist)
    err = (math.atan2(dy, dx) - pose[2] + math.pi) % (2.0 * math.pi) - math.pi
    return np.array([fwd, left, max(-1.0, min(1.0, 0.8 * err))], np.float32)


class PlannerPolicy:
    """Plan, track with pure pursuit, and replan when the map changes."""

    def __init__(
        self,
        planner: str = "astar",
        replan: str = "blocked",
        speed: float = 0.7,
        lookahead: float = 0.35,
        retry_s: float = 1.0,
        seed: int = 0,
    ) -> None:
        if planner not in PLANNERS:
            raise ValueError(f"unknown planner '{planner}'. Choose from: {', '.join(PLANNERS)}")
        if replan not in ("blocked", "change", "never"):
            raise ValueError("replan must be 'blocked', 'change' or 'never'")
        self.planner = planner
        self.replan = replan
        self.name = planner if replan == "blocked" else f"{planner}-{replan}"
        self.speed = speed
        self.lookahead = lookahead
        self.retry_s = retry_s
        self.seed = seed
        self.path: Path = []
        self.wp = 0
        self.replans = 0
        self.plan_time = 0.0
        self._last_try = -math.inf

    def reset(self, info: dict[str, Any]) -> None:
        self.path, self.wp, self.replans, self.plan_time = [], 0, 0, 0.0
        self._last_try = -math.inf
        self._plan(info)

    def _plan(self, info: dict[str, Any]) -> None:
        world: GridWorld = info["world"]
        x, y, _ = info["pose"]
        kwargs: dict[str, Any] = {} if self.planner == "astar" else {"seed": self.seed}
        t0 = time.perf_counter()
        paths = PLANNERS[self.planner](
            world, {"r": (x, y)}, {"r": tuple(info["goal"])}, FOOTPRINT + PLAN_MARGIN, **kwargs
        )
        self.plan_time += time.perf_counter() - t0
        self._last_try = info["t"]
        self.path = [(float(px), float(py)) for px, py in paths.get("r", [])]
        self.wp = 0
        self.replans += 1

    def _blocked(self, world: GridWorld) -> bool:
        """True if any remaining waypoint (or the segment to it) is now in an obstacle."""
        occ = world.to_occupancy_grid(inflation_radius=FOOTPRINT)
        remaining = self.path[self.wp :]
        for (ax, ay), (bx, by) in zip(remaining, remaining[1:], strict=False):
            n = max(1, int(math.hypot(bx - ax, by - ay) / (world.resolution / 2)))
            for k in range(n + 1):
                f = k / n
                if occ[world.world_to_cell(ax + f * (bx - ax), ay + f * (by - ay))]:
                    return True
        return False

    def act(self, obs: dict[str, np.ndarray], info: dict[str, Any]) -> np.ndarray:
        if not self.path:
            if info["t"] - self._last_try >= self.retry_s:  # e.g. waiting for a door
                self._plan(info)
            if not self.path:
                return np.zeros(3, np.float32)
        elif self.replan == "change" and info["moved"]:
            self._plan(info)
        elif self.replan == "blocked" and info["moved"] and self._blocked(info["world"]):
            self._plan(info)
        if not self.path:
            return np.zeros(3, np.float32)
        pose = info["pose"]
        last = len(self.path) - 1
        while self.wp < last and math.dist(self.path[self.wp], pose[:2]) < self.lookahead:
            self.wp += 1
        return _drive_towards(pose, self.path[self.wp], self.speed, self.lookahead)


class StraightLinePolicy:
    """Drive straight at the goal, ignoring obstacles (needs only `obs['goal']`)."""

    name = "straight"

    def __init__(self, speed: float = 0.7) -> None:
        self.speed = speed

    def reset(self, info: dict[str, Any]) -> None:
        pass

    def act(self, obs: dict[str, np.ndarray], info: dict[str, Any]) -> np.ndarray:
        bx, by, dist = (float(v) * 10.0 for v in obs["goal"])
        if dist < 1e-9:
            return np.zeros(3, np.float32)
        v = self.speed * min(1.0, dist / 0.35)
        turn = 0.8 * math.atan2(by, bx) / math.pi
        return np.array([v * bx / dist, v * by / dist, turn], np.float32)


class RandomPolicy:
    """Uniform random actions."""

    name = "random"

    def __init__(self, seed: int = 0) -> None:
        self.rng = np.random.default_rng(seed)

    def reset(self, info: dict[str, Any]) -> None:
        pass

    def act(self, obs: dict[str, np.ndarray], info: dict[str, Any]) -> np.ndarray:
        return self.rng.uniform(-1.0, 1.0, 3).astype(np.float32)


class CallablePolicy:
    """Any `fn(obs) -> action` (a trained RL model, a VLA adapter, ...)."""

    def __init__(self, fn: Callable[[dict[str, np.ndarray]], Any], name: str = "callable") -> None:
        self.fn = fn
        self.name = name

    def reset(self, info: dict[str, Any]) -> None:
        pass

    def act(self, obs: dict[str, np.ndarray], info: dict[str, Any]) -> np.ndarray:
        return np.clip(np.asarray(self.fn(obs), np.float32).reshape(3), -1.0, 1.0)


def make_policy(name: str, seed: int = 0) -> NavPolicy:
    """Policy by name: astar, rrt_star, aco (optionally -change / -never), straight, random."""
    if name == "straight":
        return StraightLinePolicy()
    if name == "random":
        return RandomPolicy(seed)
    planner, _, mode = name.partition("-")
    return PlannerPolicy(planner, replan=mode or "blocked", seed=seed)


BASELINES: tuple[str, ...] = ("astar", "astar-never", "rrt_star", "aco", "straight", "random")

__all__ = [
    "BASELINES",
    "CallablePolicy",
    "NavPolicy",
    "PlannerPolicy",
    "RandomPolicy",
    "StraightLinePolicy",
    "make_policy",
]
