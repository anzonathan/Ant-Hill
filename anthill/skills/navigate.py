"""Navigation skill with A* planning and pure-pursuit path tracking."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation, Path, Pose

PlannerFn = Callable[
    [Any, dict[str, tuple[float, float]], dict[str, tuple[float, float]], float],
    dict[str, Path],
]


class NavigateSkill:
    """Navigate an ant along an A* planned path (or straight-line goal) using pure pursuit."""

    def __init__(
        self,
        world: Any = None,
        planner: PlannerFn | None = None,
        footprint_radius: float | None = None,
        lookahead: float = 0.3,
        goal_tol: float = 0.15,
        max_steps: int = 4000,
        speed_scale: float = 0.8,
        k_omega: float = 2.5,
    ) -> None:
        self.world = world
        self.planner = planner
        self.footprint_radius = footprint_radius
        self.lookahead = lookahead
        self.goal_tol = goal_tol
        self.max_steps = max_steps
        self.speed_scale = speed_scale
        self.k_omega = k_omega

        self._path: Path = []
        self._wp = 0
        self._goal: tuple[float, float] = (0.0, 0.0)
        self._steps = 0
        self._reached = False
        self._failed = False

    def start(self, ant: Ant, goal: Any) -> None:
        """Initialize navigation toward `goal` (a `(x, y)` point, `Pose`, or explicit path)."""
        self._steps = 0
        self._reached = False
        self._failed = False
        self._wp = 0

        if isinstance(goal, (list, tuple)) and goal and all(
            isinstance(pt, (list, tuple)) and len(pt) == 2 for pt in goal
        ):
            self._path = [(float(pt[0]), float(pt[1])) for pt in goal]
            self._goal = self._path[-1] if self._path else (0.0, 0.0)
        else:
            self._goal = self._coerce_goal(goal)
            self._path = self._plan(ant, self._goal)

    def replan(self, path: Path) -> None:
        """Swap in a new path to the same goal, keeping the step budget already used."""
        if path:
            self._path = [(float(x), float(y)) for x, y in path]
            self._wp = 0

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Compute a pure-pursuit velocity command toward the lookahead waypoint."""
        if self._reached or self._failed:
            return BodyCommand()
        self._steps += 1

        pose = ant.state.pose
        target = self._lookahead(pose)
        dx = target[0] - pose.x
        dy = target[1] - pose.y
        dist = math.hypot(dx, dy)

        if dist <= self.goal_tol:
            self._reached = True
            return BodyCommand()
        if self._steps >= self.max_steps:
            self._failed = True
            return BodyCommand()

        angle = math.atan2(dy, dx) - pose.theta
        angle = (angle + math.pi) % (2.0 * math.pi) - math.pi

        vmax = ant.embodiment.max_linear_speed * self.speed_scale
        wmax = ant.embodiment.max_angular_speed
        v = vmax * min(1.0, dist / self.lookahead)

        if ant.embodiment.is_holonomic:
            vx = v * math.cos(angle)
            vy = v * math.sin(angle)
        else:
            vx = v * max(0.0, math.cos(angle))
            vy = 0.0

        wz = max(-wmax, min(wmax, self.k_omega * angle))
        return BodyCommand(vx=vx, vy=vy, wz=wz)

    def done(self) -> bool:
        """Return True when the goal is reached or the skill times out."""
        return self._reached or self._failed

    def success(self) -> bool:
        """Return True when the goal is reached within tolerance."""
        return self._reached

    def _lookahead(self, pose: Pose) -> tuple[float, float]:
        if not self._path:
            return self._goal
        path = self._path
        while self._wp < len(path) - 1:
            d = math.hypot(path[self._wp][0] - pose.x, path[self._wp][1] - pose.y)
            if d < self.lookahead:
                self._wp += 1
            else:
                break
        return path[self._wp]

    def _plan(self, ant: Ant, goal: tuple[float, float]) -> Path:
        if self.world is None or self.planner is None:
            return [goal]
        footprint = (
            self.footprint_radius
            if self.footprint_radius is not None
            else ant.embodiment.footprint_radius
        )
        pose = ant.state.pose
        paths = self.planner(
            self.world,
            {ant.name: (pose.x, pose.y)},
            {ant.name: goal},
            footprint,
        )
        planned = paths.get(ant.name, [])
        return planned if planned else [goal]

    @staticmethod
    def _coerce_goal(goal: Any) -> tuple[float, float]:
        if isinstance(goal, Pose):
            return (goal.x, goal.y)
        if isinstance(goal, (list, tuple)) and len(goal) == 2:
            return (float(goal[0]), float(goal[1]))
        raise TypeError(f"Unsupported navigation goal type: {type(goal)!r}")
