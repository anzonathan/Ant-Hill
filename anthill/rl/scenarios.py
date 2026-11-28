"""Seeded navigation scenarios with changing obstacles, in increasing difficulty.

`make_scenario(level, seed)` always returns the same scenario for the same arguments,
so a seed identifies an episode exactly. Levels:

| Level      | Static map            | Changing obstacles                                       |
|------------|-----------------------|----------------------------------------------------------|
| `static`   | random clutter        | none (sanity check: planners should be near-perfect)     |
| `movers`   | random clutter        | 3 slow patrols (0.2-0.4 m/s)                             |
| `doors`    | clutter + a wall      | 2 doors in the wall (cycle closed/open) + 2 patrols      |
| `hard`     | clutter + a wall      | doors, 4 fast patrols (0.5-0.8 m/s), a pop-up on the     |
|            |                       | initial shortest path, an obstacle that vanishes         |
| `ood`      | clutter + a wall      | doors + 3 *random-walk* movers: a behaviour never used   |
|            |                       | at the training levels, to test generalisation           |

Splits: training uses seeds below `TEST_SEED_START`; `test_seeds(n)` returns the fixed
held-out seeds used for every reported result. Start and goal are at least
`MIN_START_GOAL` metres apart along the static map and are kept clear of every moving
obstacle's route, so no episode is lost before the robot moves.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from anthill.planning.astar import plan as plan_astar
from anthill.rl.dynamics import Door, ObstacleSchedule, Patrol, RandomWalk, Timed
from anthill.rl.geodesic import GeodesicField
from anthill.worlds.builder import add_random_obstacles, make_empty_world
from anthill.worlds.grid import CircleObstacle, GridWorld, RectObstacle

LEVELS: tuple[str, ...] = ("static", "movers", "doors", "hard", "ood")
TRAIN_LEVELS: tuple[str, ...] = ("static", "movers", "doors", "hard")
TEST_SEED_START = 10_000
WIDTH, HEIGHT, RESOLUTION = 12.0, 8.0, 0.25
FOOTPRINT = 0.15  # point robot (anthill.embodiments.point_robot)
NOMINAL_SPEED = 0.8  # m/s, used only to size the time limit
MIN_START_GOAL = 6.0  # metres along the static map
CLEARANCE = 0.6  # moving obstacles stay this far from start and goal (plus radii)


@dataclass(frozen=True, slots=True)
class NavScenario:
    """One episode's setup: map, changing obstacles, start, goal and limits."""

    level: str
    seed: int
    schedule: ObstacleSchedule
    start: tuple[float, float]
    goal: tuple[float, float]
    # Path length on the static map (no dynamic obstacles, doors open): a lower bound
    # on any route, used as the reference for SPL.
    shortest: float
    time_limit: float

    @property
    def world(self) -> GridWorld:
        return self.schedule.static


def test_seeds(n: int) -> list[int]:
    """The fixed held-out seeds (never used for training)."""
    return list(range(TEST_SEED_START, TEST_SEED_START + n))


def _wall_with_gaps(
    world: GridWorld, rng: np.random.Generator
) -> list[RectObstacle]:
    """Vertical wall at mid-width with two 1 m gaps; returns the gap rectangles (doors)."""
    x0, x1 = WIDTH / 2 - 0.15, WIDTH / 2 + 0.15
    gap = 1.0
    lo = float(rng.uniform(0.8, HEIGHT / 2 - gap - 0.4))
    hi = float(rng.uniform(HEIGHT / 2 + 0.4, HEIGHT - gap - 0.8))
    edges = [0.0, lo, lo + gap, hi, hi + gap, HEIGHT]
    for i, (a, b) in enumerate([(edges[0], edges[1]), (edges[2], edges[3]), (edges[4], edges[5])]):
        world.rects.append(RectObstacle(x0, a, x1, b, name=f"wall_{i}"))
    return [
        RectObstacle(x0, lo, x1, lo + gap, name="door_0"),
        RectObstacle(x0, hi, x1, hi + gap, name="door_1"),
    ]


def _clear_of(p: tuple[float, float], pts: list[tuple[float, float]], d: float) -> bool:
    return all(math.dist(p, q) >= d for q in pts)


def _segment_clear(
    a: tuple[float, float], b: tuple[float, float], keep: list[tuple[float, float]], d: float
) -> bool:
    """True if segment a-b stays at least `d` from every point in `keep`."""
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    seg2 = vx * vx + vy * vy
    for px, py in keep:
        f = 0.0 if seg2 == 0.0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / seg2))
        if math.hypot(ax + f * vx - px, ay + f * vy - py) < d:
            return False
    return True


def _free_point(
    occ_world: GridWorld, rng: np.random.Generator, margin: float
) -> tuple[float, float]:
    occ = occ_world.to_occupancy_grid(inflation_radius=margin)
    free = np.argwhere(~occ)
    r, c = free[int(rng.integers(len(free)))]
    return occ_world.cell_to_world(int(r), int(c))


def _patrols(
    world: GridWorld,
    rng: np.random.Generator,
    n: int,
    speed: tuple[float, float],
    keep: list[tuple[float, float]],
) -> list[Patrol]:
    out: list[Patrol] = []
    for i in range(n):
        for _ in range(200):
            radius = float(rng.uniform(0.2, 0.35))
            a = _free_point(world, rng, radius + 0.1)
            b = _free_point(world, rng, radius + 0.1)
            if not 1.5 <= math.dist(a, b) <= 6.0:
                continue
            if not _segment_clear(a, b, keep, radius + FOOTPRINT + CLEARANCE):
                continue
            out.append(
                Patrol(
                    points=(a, b),
                    radius=radius,
                    speed=float(rng.uniform(*speed)),
                    phase=float(rng.uniform(0.0, 2.0 * math.dist(a, b))),
                    name=f"patrol_{i}",
                )
            )
            break
    return out


def _walkers(
    rng: np.random.Generator, n: int, keep: list[tuple[float, float]], seed: int
) -> list[RandomWalk]:
    out: list[RandomWalk] = []
    for i in range(n):
        for attempt in range(200):
            w = RandomWalk(
                box=(0.6, 0.6, WIDTH - 0.6, HEIGHT - 0.6),
                radius=float(rng.uniform(0.2, 0.3)),
                speed=float(rng.uniform(0.3, 0.6)),
                seed=seed * 101 + i * 7 + attempt,
                name=f"walker_{i}",
            )
            route = list(w._route)
            d = w.radius + FOOTPRINT + CLEARANCE
            if all(_segment_clear(a, b, keep, d) for a, b in zip(route, route[1:], strict=False)):
                out.append(w)
                break
    return out


def _start_goal(
    world: GridWorld, rng: np.random.Generator, split_wall: bool
) -> tuple[tuple[float, float], tuple[float, float], float]:
    for _ in range(500):
        start = _free_point(world, rng, FOOTPRINT + 0.2)
        goal = _free_point(world, rng, FOOTPRINT + 0.2)
        if split_wall and (start[0] - WIDTH / 2) * (goal[0] - WIDTH / 2) > 0:
            continue  # with a wall, start and goal must be on opposite sides
        field = GeodesicField(goal, FOOTPRINT)
        field.update(world)
        d = field.distance_at(*start)
        if MIN_START_GOAL <= d < math.inf:
            return start, goal, d
    raise RuntimeError("could not place a start and goal; the map is too crowded")


def make_scenario(level: str, seed: int) -> NavScenario:
    """The scenario for (`level`, `seed`); identical every time."""
    if level not in LEVELS:
        raise ValueError(f"unknown level '{level}'. Choose from: {', '.join(LEVELS)}")
    rng = np.random.default_rng([LEVELS.index(level), seed])
    world = make_empty_world(WIDTH, HEIGHT, RESOLUTION)
    has_wall = level in ("doors", "hard", "ood")
    doors = _wall_with_gaps(world, rng) if has_wall else []
    add_random_obstacles(world, n=6 if has_wall else 9, seed=int(rng.integers(1 << 31)),
                         min_size=0.3, max_size=0.9, margin=0.5)
    # Keep door openings clear of clutter, so an open door is really passable.
    world.circles = [
        c for c in world.circles
        if all(abs(c.x - WIDTH / 2) > c.radius + 0.6 or not (d.y_min - 0.6 < c.y < d.y_max + 0.6)
               for d in doors)
    ]
    # The static map has the door gaps open: the doors themselves are dynamic obstacles.
    open_world = GridWorld(WIDTH, HEIGHT, RESOLUTION, list(world.circles), list(world.rects))
    start, goal, shortest = _start_goal(open_world, rng, split_wall=has_wall)
    keep = [start, goal]

    dynamic: list = []
    for i, rect in enumerate(doors):
        dynamic.append(
            Door(rect=rect, closed_s=float(rng.uniform(5.0, 9.0)),
                 open_s=float(rng.uniform(5.0, 9.0)), phase_s=float(rng.uniform(0.0, 14.0)))
        )
    if level == "movers":
        dynamic += _patrols(open_world, rng, 3, (0.2, 0.4), keep)
    elif level == "doors":
        dynamic += _patrols(open_world, rng, 2, (0.2, 0.4), keep)
    elif level == "hard":
        dynamic += _patrols(open_world, rng, 4, (0.5, 0.8), keep)
        path = plan_astar(open_world, {"r": start}, {"r": goal}, FOOTPRINT).get("r", [])
        if len(path) > 4:
            # Pop-up on the initial shortest route, well ahead of the robot.
            px, py = path[int(len(path) * float(rng.uniform(0.45, 0.65)))]
            if _clear_of((px, py), keep, 0.4 + FOOTPRINT + CLEARANCE):
                dynamic.append(
                    Timed(CircleObstacle(px, py, 0.4, name="popup"),
                          appear_s=float(rng.uniform(2.0, 5.0)))
                )
        # An obstacle that blocks part of the map, then vanishes and opens a shortcut.
        vx, vy = _free_point(open_world, rng, 0.6)
        if _clear_of((vx, vy), keep, 0.5 + FOOTPRINT + CLEARANCE):
            dynamic.append(
                Timed(CircleObstacle(vx, vy, 0.5, name="vanishing"),
                      appear_s=0.0, vanish_s=float(rng.uniform(6.0, 14.0)))
            )
    elif level == "ood":
        dynamic += _walkers(rng, 3, keep, seed)

    time_limit = float(min(150.0, max(40.0, 4.0 * shortest / NOMINAL_SPEED + 20.0)))
    return NavScenario(
        level=level,
        seed=seed,
        schedule=ObstacleSchedule(static=open_world, dynamic=dynamic),
        start=start,
        goal=goal,
        shortest=shortest,
        time_limit=time_limit,
    )


__all__ = [
    "LEVELS",
    "TEST_SEED_START",
    "TRAIN_LEVELS",
    "NavScenario",
    "make_scenario",
    "test_seeds",
]
