"""Obstacles that change during an episode.

Every dynamic obstacle is a *pure function of time*: `at(t)` returns the obstacle that
exists at time `t` (seconds), or None when it is absent. Nothing is stepped or stored,
so an episode is fully determined by its scenario (and therefore by its seed), any time
can be inspected directly, and every policy sees exactly the same obstacles.

Behaviours:

- `Patrol`     a circle moving back and forth along a polyline at constant speed
- `RandomWalk` a circle drifting between seeded waypoints inside a box (smooth, but
               less predictable than a patrol; used for out-of-distribution tests)
- `Door`       a rectangle that is closed for `closed_s`, then open for `open_s`, repeating
- `Timed`      a circle or rectangle present only between `appear_s` and `vanish_s`:
               a pop-up blocks a route mid-episode, a vanishing obstacle opens a shortcut

`ObstacleSchedule.world_at(t)` combines the static map with the obstacles active at
`t` into a plain `GridWorld`, which the simulator, the planners and the occupancy grid
all understand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from anthill.worlds.grid import CircleObstacle, GridWorld, RectObstacle

Obstacle = CircleObstacle | RectObstacle
# Obstacles that only pass through: left out of the route map (see `world_at`).
MOVING_KINDS = frozenset({"patrol", "random_walk"})


class DynamicObstacle(Protocol):
    """Anything that can say which obstacle exists at time `t`."""

    kind: str

    def at(self, t: float) -> Obstacle | None: ...


def _along(points: list[tuple[float, float]], s: float) -> tuple[float, float]:
    """Point at arc length `s` along a polyline (clamped to its ends)."""
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        seg = math.hypot(bx - ax, by - ay)
        if s <= seg or seg == 0.0:
            f = 0.0 if seg == 0.0 else s / seg
            return ax + f * (bx - ax), ay + f * (by - ay)
        s -= seg
    return points[-1]


def _length(points: list[tuple[float, float]]) -> float:
    return sum(
        math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:], strict=False)
    )


@dataclass(frozen=True, slots=True)
class Patrol:
    """Circle moving back and forth along `points` at `speed` m/s, starting at `phase` m."""

    points: tuple[tuple[float, float], ...]
    radius: float
    speed: float
    phase: float = 0.0
    name: str = "patrol"
    kind: str = "patrol"

    def at(self, t: float) -> CircleObstacle:
        pts = list(self.points)
        length = _length(pts)
        if length == 0.0:
            x, y = pts[0]
        else:
            s = (self.phase + self.speed * t) % (2.0 * length)
            x, y = _along(pts, s if s <= length else 2.0 * length - s)  # ping-pong
        return CircleObstacle(x=x, y=y, radius=self.radius, name=self.name)


@dataclass(frozen=True, slots=True)
class RandomWalk:
    """Circle visiting seeded random waypoints inside `box` = (x0, y0, x1, y1), looping."""

    box: tuple[float, float, float, float]
    radius: float
    speed: float
    seed: int
    n_waypoints: int = 12
    name: str = "walker"
    kind: str = "random_walk"
    _route: tuple[tuple[float, float], ...] = field(default=(), compare=False)

    def __post_init__(self) -> None:
        rng = np.random.default_rng(self.seed)
        x0, y0, x1, y1 = self.box
        pts = [
            (float(rng.uniform(x0, x1)), float(rng.uniform(y0, y1)))
            for _ in range(self.n_waypoints)
        ]
        object.__setattr__(self, "_route", (*pts, pts[0]))  # closed loop

    def at(self, t: float) -> CircleObstacle:
        route = list(self._route)
        length = _length(route)
        x, y = _along(route, (self.speed * t) % length) if length else route[0]
        return CircleObstacle(x=x, y=y, radius=self.radius, name=self.name)


@dataclass(frozen=True, slots=True)
class Door:
    """Rectangle closed for `closed_s`, then open for `open_s`, repeating from `phase_s`."""

    rect: RectObstacle
    closed_s: float
    open_s: float
    phase_s: float = 0.0
    kind: str = "door"

    def at(self, t: float) -> RectObstacle | None:
        period = self.closed_s + self.open_s
        return self.rect if (t + self.phase_s) % period < self.closed_s else None


@dataclass(frozen=True, slots=True)
class Timed:
    """Obstacle present from `appear_s` until `vanish_s` (None = until the end)."""

    obstacle: Obstacle
    appear_s: float = 0.0
    vanish_s: float | None = None
    kind: str = "timed"

    def at(self, t: float) -> Obstacle | None:
        if t < self.appear_s:
            return None
        if self.vanish_s is not None and t >= self.vanish_s:
            return None
        return self.obstacle


@dataclass(slots=True)
class ObstacleSchedule:
    """A static map plus the dynamic obstacles layered on it."""

    static: GridWorld
    dynamic: list[DynamicObstacle] = field(default_factory=list)

    def active(self, t: float, moving: bool = True) -> list[Obstacle]:
        """Obstacles present at `t`; `moving=False` leaves out patrols and random walkers."""
        out = [d.at(t) for d in self.dynamic if moving or d.kind not in MOVING_KINDS]
        return [o for o in out if o is not None]

    def world_at(self, t: float, moving: bool = True) -> GridWorld:
        """The map at time `t`: static obstacles plus the active dynamic ones.

        `moving=False` gives the *route map*: walls, doors, pop-ups and vanishing
        obstacles, but not the obstacles that only pass through.
        """
        active = self.active(t, moving=moving)
        return GridWorld(
            width=self.static.width,
            height=self.static.height,
            resolution=self.static.resolution,
            circles=[*self.static.circles, *(o for o in active if isinstance(o, CircleObstacle))],
            rects=[*self.static.rects, *(o for o in active if isinstance(o, RectObstacle))],
        )

    def signature(
        self, t: float, precision: float = 1e-3, moving: bool = True
    ) -> tuple[object, ...]:
        """Hashable summary of the active obstacles, to detect a change cheaply."""

        def key(o: Obstacle) -> tuple[object, ...]:
            if isinstance(o, CircleObstacle):
                return ("c", round(o.x / precision), round(o.y / precision), o.radius)
            return ("r", o.x_min, o.y_min, o.x_max, o.y_max)

        return tuple(key(o) for o in self.active(t, moving=moving))

    @property
    def kinds(self) -> list[str]:
        return [d.kind for d in self.dynamic]


__all__ = [
    "Door",
    "DynamicObstacle",
    "ObstacleSchedule",
    "Patrol",
    "RandomWalk",
    "Timed",
]
