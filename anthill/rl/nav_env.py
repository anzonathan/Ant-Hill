"""Gymnasium environment: drive one robot to a goal while obstacles change.

Wraps the fast 2D simulator (`Sim2DBackend`) and an `ObstacleSchedule`. One episode is
one `NavScenario` (see `anthill.rl.scenarios`), picked by level and scenario seed.

Observation (`Dict`), everything float32 and bounded:

| Key         | Shape        | Meaning                                                      |
|-------------|--------------|--------------------------------------------------------------|
| `lidar`     | (num_rays,)  | ranges / lidar_range, ray 0 straight ahead, counter-clockwise |
| `local_map` | (1, N, N)    | occupancy around the robot, world-aligned (row 0 = south),   |
|             |              | 1 = obstacle or outside the map; dynamic obstacles included  |
| `goal`      | (3,)         | goal in the robot frame: dx/10, dy/10, distance/10 (metres)   |
| `heading`   | (2,)         | cos θ, sin θ (to relate `local_map` to the robot frame)     |
| `velocity`  | (3,)         | vx, vy, wz as fractions of the robot's top speeds            |

Action: `Box(-1, 1, (3,))` = forward, left, turn as fractions of top speed, the same
`Drive` the keyboard sends (`anthill.control.teleop`). The robot is commanded every
`control_dt` (0.1 s); the simulator integrates at `sim_dt` (0.02 s) and moves the
dynamic obstacles at the same rate.

Reward (per control step, see `RewardConfig`):

    progress * (d(prev position) - d(position))   geodesic distance d on the current
                                                  ROUTE map (see below)
  + success   once, on reaching the goal
  + collision on each new contact with an obstacle
  + time      every step

The route map is the map at the current time *without the moving obstacles*: walls,
doors, pop-ups and vanishing obstacles decide which route is shortest; patrols and
random walkers only pass through, and count through collisions and the lidar. This keeps
the reward from chasing every passing obstacle and means the field is rebuilt only when
the route map changes (a door, a pop-up), not every step. Using the current route map
for both terms makes progress depend only on the robot's own motion: a door closing
does not punish the robot, it only changes the field.

`info` carries everything a classical planner needs (current map, pose, goal) plus the
quantities the evaluation measures. Planner baselines use it; a learned policy should
use the observation only (the map in `info` is privileged information).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from anthill.backends.sim2d import Sim2DBackend
from anthill.control.teleop import Drive
from anthill.core.types import Pose
from anthill.embodiments import make_point_robot
from anthill.rl.geodesic import GeodesicField
from anthill.rl.scenarios import TEST_SEED_START, TRAIN_LEVELS, NavScenario, make_scenario
from anthill.worlds.grid import GridWorld

ROBOT = "robot"


@dataclass(frozen=True, slots=True)
class RewardConfig:
    progress: float = 1.0  # per metre of geodesic progress
    success: float = 10.0
    collision: float = -1.0  # per new contact
    time: float = -0.01  # per control step


class AnthillNavEnv(gym.Env[dict[str, Any], np.ndarray]):
    """Point-to-goal navigation among changing obstacles (one robot)."""

    metadata = {"render_modes": ["rgb_array"], "render_fps": 10}

    def __init__(
        self,
        levels: tuple[str, ...] | list[str] = TRAIN_LEVELS,
        seed_range: tuple[int, int] = (0, TEST_SEED_START),
        control_dt: float = 0.1,
        sim_dt: float = 0.02,
        num_rays: int = 32,
        lidar_range: float = 4.0,
        local_map_cells: int = 24,
        goal_tol: float = 0.25,
        reward: RewardConfig | None = None,
        terminate_on_collision: bool = False,
        render_mode: str | None = None,
    ) -> None:
        if render_mode not in (None, "rgb_array"):
            raise ValueError("render_mode must be None or 'rgb_array'")
        self.levels = tuple(levels)
        self.seed_range = seed_range
        self.control_dt = control_dt
        self.sim_dt = sim_dt
        self.substeps = max(1, round(control_dt / sim_dt))
        self.num_rays = num_rays
        self.lidar_range = lidar_range
        self.local_map_cells = local_map_cells
        self.goal_tol = goal_tol
        self.reward_cfg = reward or RewardConfig()
        self.terminate_on_collision = terminate_on_collision
        self.render_mode = render_mode
        self.embodiment = make_point_robot()

        n = local_map_cells
        self.observation_space: spaces.Dict = spaces.Dict(  # type: ignore[assignment]
            {
                "lidar": spaces.Box(0.0, 1.0, (num_rays,), np.float32),
                "local_map": spaces.Box(0.0, 1.0, (1, n, n), np.float32),
                "goal": spaces.Box(-2.0, 2.0, (3,), np.float32),  # 12 x 8 m map: <= 1.45
                "heading": spaces.Box(-1.0, 1.0, (2,), np.float32),
                "velocity": spaces.Box(-1.0, 1.0, (3,), np.float32),
            }
        )
        self.action_space = spaces.Box(-1.0, 1.0, (3,), np.float32)

        # "slide": on contact the robot keeps the motion along the obstacle's surface, as
        # a real robot scraping a wall would. ("stop" froze it for good when a tracker
        # grazed a door jamb.) Contacts still count as collisions.
        self.backend = Sim2DBackend(
            num_rays=num_rays, max_range=lidar_range, collision_mode="slide"
        )
        self.scenario: NavScenario | None = None
        self.field: GeodesicField | None = None
        self.world: GridWorld | None = None
        self.t = 0.0
        self.steps = 0
        self._signature: tuple[object, ...] = ()
        self._route_signature: tuple[object, ...] = ()
        self._in_contact = False
        self._moved = False
        self.collisions = 0
        self.path_length = 0.0

    # -- episode ------------------------------------------------------------
    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
        """Start an episode. `options` may fix `level` and `scenario_seed` (evaluation)."""
        super().reset(seed=seed)
        options = options or {}
        level = options.get("level") or self.levels[int(self.np_random.integers(len(self.levels)))]
        scenario_seed = options.get("scenario_seed")
        if scenario_seed is None:
            scenario_seed = int(self.np_random.integers(*self.seed_range))
        self.scenario = make_scenario(str(level), int(scenario_seed))
        self.t, self.steps, self.collisions, self.path_length = 0.0, 0, 0, 0.0
        self._in_contact = False

        self.world = self.scenario.schedule.world_at(0.0)
        self._signature = self.scenario.schedule.signature(0.0)
        self.backend.reset(self.world, seed=int(scenario_seed))
        sx, sy = self.scenario.start
        gx, gy = self.scenario.goal
        self.backend.spawn(self.embodiment, ROBOT, Pose(sx, sy, math.atan2(gy - sy, gx - sx)))
        self.field = GeodesicField(self.scenario.goal, self.embodiment.footprint_radius)
        self._route_signature = self.scenario.schedule.signature(0.0, moving=False)
        self.field.update(self.scenario.schedule.world_at(0.0, moving=False))
        return self._obs(), self._info(changed=True, collided=False)

    def step(
        self, action: np.ndarray
    ) -> tuple[dict[str, np.ndarray], float, bool, bool, dict[str, Any]]:
        assert self.scenario is not None and self.field is not None
        a = np.asarray(action, dtype=np.float64).reshape(3)
        cmd = Drive.clipped(float(a[0]), float(a[1]), float(a[2])).to_command(self.embodiment)
        before = self.backend.get_state(ROBOT).pose
        collided = False
        self._moved = False
        for _ in range(self.substeps):
            self.t += self.sim_dt
            signature = self.scenario.schedule.signature(self.t)
            if signature != self._signature:  # an obstacle moved, appeared or vanished
                self._signature = signature
                self._moved = True
                self.world = self.scenario.schedule.world_at(self.t)
                self.backend.update_obstacles(self.world)
                collided |= self._push_out()
            self.backend.step({ROBOT: cmd}, self.sim_dt)
            collided |= any(
                ROBOT in (c.entity_a, c.entity_b) for c in self.backend.check_collisions()
            )
        self.steps += 1
        after = self.backend.get_state(ROBOT).pose
        self.path_length += math.hypot(after.x - before.x, after.y - before.y)

        assert self.world is not None
        route_signature = self.scenario.schedule.signature(self.t, moving=False)
        changed = False
        if route_signature != self._route_signature:  # door, pop-up or vanishing obstacle
            self._route_signature = route_signature
            changed = self.field.update(self.scenario.schedule.world_at(self.t, moving=False))
        d_before = self.field.distance_at(before.x, before.y)
        d_after = self.field.distance_at(after.x, after.y)
        progress = d_before - d_after if math.isfinite(d_before) and math.isfinite(d_after) else 0.0

        new_contact = collided and not self._in_contact
        self._in_contact = collided
        self.collisions += int(new_contact)
        success = math.dist((after.x, after.y), self.scenario.goal) <= self.goal_tol
        r = self.reward_cfg
        reward = r.progress * progress + r.time + (r.collision if new_contact else 0.0)
        reward += r.success if success else 0.0

        terminated = success or (self.terminate_on_collision and new_contact)
        truncated = not terminated and self.t >= self.scenario.time_limit
        info = self._info(changed=changed, collided=collided)
        info["success"] = success
        return self._obs(), float(reward), terminated, truncated, info

    def _push_out(self) -> bool:
        """If an obstacle appeared on the robot (door closing, mover), shove it clear.

        Without this the robot overlaps the obstacle and every move still overlaps, so the
        collision handling holds it in place for the rest of the episode.
        """
        assert self.world is not None
        pose = self.backend.get_state(ROBOT).pose
        r = self.embodiment.footprint_radius
        if not self.world.check_disc_obstacle_collisions(pose.x, pose.y, r):
            return False
        occ = self.world.to_occupancy_grid(inflation_radius=r + 0.02)
        rows, cols = np.nonzero(~occ)
        if rows.size == 0:
            return True
        xs = (cols + 0.5) * self.world.resolution
        ys = (rows + 0.5) * self.world.resolution
        i = int(np.argmin((xs - pose.x) ** 2 + (ys - pose.y) ** 2))
        idx = self.backend._name_to_idx[ROBOT]
        self.backend._poses[idx, 0], self.backend._poses[idx, 1] = xs[i], ys[i]
        self.backend._vels[idx, :] = 0.0
        return True

    # -- observation --------------------------------------------------------
    def _obs(self) -> dict[str, np.ndarray]:
        assert self.scenario is not None and self.world is not None
        state = self.backend.get_state(ROBOT)
        pose = state.pose
        lidar = self.backend.get_observation(ROBOT).ranges / self.lidar_range
        dx, dy = self.scenario.goal[0] - pose.x, self.scenario.goal[1] - pose.y
        c, s = math.cos(pose.theta), math.sin(pose.theta)
        bx, by = c * dx + s * dy, -s * dx + c * dy  # goal in the robot frame
        emb = self.embodiment
        vx = c * state.vx + s * state.vy
        vy = -s * state.vx + c * state.vy
        return {
            "lidar": np.clip(lidar, 0.0, 1.0).astype(np.float32),
            "local_map": self._local_map(pose.x, pose.y)[None].astype(np.float32),
            "goal": np.array([bx / 10.0, by / 10.0, math.hypot(dx, dy) / 10.0], np.float32),
            "heading": np.array([c, s], np.float32),
            "velocity": np.clip(
                [vx / emb.max_linear_speed, vy / emb.max_linear_speed,
                 state.wz / emb.max_angular_speed], -1.0, 1.0
            ).astype(np.float32),
        }

    def _local_map(self, x: float, y: float) -> np.ndarray:
        """N x N window of the (un-inflated) occupancy grid centred on the robot."""
        assert self.world is not None
        occ = self.world.to_occupancy_grid(inflation_radius=0.0)
        n = self.local_map_cells
        padded = np.pad(occ, n, constant_values=True)  # outside the map = blocked
        r, c = self.world.world_to_cell(x, y)
        r0, c0 = r + n - n // 2, c + n - n // 2
        return padded[r0 : r0 + n, c0 : c0 + n]

    def _info(self, changed: bool, collided: bool) -> dict[str, Any]:
        assert self.scenario is not None and self.field is not None
        pose = self.backend.get_state(ROBOT).pose
        return {
            "t": self.t,
            "pose": (pose.x, pose.y, pose.theta),
            "goal": self.scenario.goal,
            "world": self.world,
            # The route map changed this step (door, pop-up, vanishing obstacle).
            "changed": changed,
            # Any obstacle moved, appeared or vanished this step (movers included).
            "moved": self._moved,
            "collided": collided,
            "collisions": self.collisions,
            "geodesic": self.field.distance_at(pose.x, pose.y),
            "path_length": self.path_length,
            "shortest": self.scenario.shortest,
            "level": self.scenario.level,
            "scenario_seed": self.scenario.seed,
            "time_limit": self.scenario.time_limit,
            "success": False,
        }

    # -- rendering ----------------------------------------------------------
    def render(self) -> np.ndarray | None:
        """Top-down RGB image (H, W, 3), 4 px per 0.25 m cell; north is up."""
        if self.render_mode != "rgb_array" or self.scenario is None or self.world is None:
            return None
        return render_topdown(
            self.scenario.schedule.static,
            self.world,
            self.backend.get_state(ROBOT).pose,
            self.scenario.goal,
            self.embodiment.footprint_radius,
        )


def render_topdown(
    static: GridWorld,
    world: GridWorld,
    pose: Pose,
    goal: tuple[float, float],
    footprint: float,
    px_per_m: int = 16,
) -> np.ndarray:
    """Static obstacles grey, changing ones red, goal green, robot blue with a heading tick."""
    fine = 1.0 / px_per_m

    def raster(w: GridWorld) -> np.ndarray:
        return GridWorld(w.width, w.height, fine, w.circles, w.rects).to_occupancy_grid()

    occ_static, occ_all = raster(static), raster(world)
    img = np.full((*occ_all.shape, 3), 245, np.uint8)
    img[occ_all] = (220, 60, 50)
    img[occ_static] = (110, 110, 110)
    h, w = occ_all.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = (xx + 0.5) * fine, (yy + 0.5) * fine
    img[(cx - goal[0]) ** 2 + (cy - goal[1]) ** 2 <= 0.2**2] = (40, 170, 70)
    img[(cx - pose.x) ** 2 + (cy - pose.y) ** 2 <= footprint**2] = (40, 90, 220)
    for k in np.linspace(0.0, footprint * 1.6, 8):
        px = int((pose.x + k * math.cos(pose.theta)) / fine)
        py = int((pose.y + k * math.sin(pose.theta)) / fine)
        if 0 <= px < w and 0 <= py < h:
            img[py, px] = (10, 30, 90)
    return img[::-1].copy()  # row 0 at the top = north


gym.register(id="Anthill/DynamicNav-v0", entry_point="anthill.rl.nav_env:AnthillNavEnv")

__all__ = ["AnthillNavEnv", "RewardConfig", "render_topdown"]
