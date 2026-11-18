"""Fast pure-NumPy 2D kinematic simulation backend and Matplotlib renderer."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

import matplotlib
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from anthill.core.embodiment import Embodiment
from anthill.core.task import Task, TaskStatus
from anthill.core.trails import Trails
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose
from anthill.core.types import Path as PlanPath
from anthill.worlds.grid import GridWorld

CollisionMode = Literal["stop", "slide", "none"]


class Sim2DBackend:
    """Pure-NumPy 2D kinematic simulation backend.

    Features:
    - Vectorized kinematic integration with per-embodiment speed and acceleration limits.
    - Holonomic (`KIWI`, `MECANUM`, `HOLONOMIC`) and non-holonomic (`DIFF`) constraints.
    - Circle-circle, circle-rectangle, wall, and robot-robot collision detection with
      configurable `'stop'`, `'slide'`, or `'none'` response.
    - Vectorized analytic N-ray LiDAR range sensor against walls, circles, rectangles, and robots.
    - Matplotlib renderer supporting interactive display, headless RGB frames, and GIF export.
    """

    def __init__(
        self,
        num_rays: int = 16,
        max_range: float = 6.0,
        collision_mode: CollisionMode = "stop",
        headless: bool = True,
        record_frames: bool = False,
    ) -> None:
        if num_rays <= 0 or max_range <= 0.0:
            raise ValueError("num_rays and max_range must be positive.")
        if collision_mode not in ("stop", "slide", "none"):
            raise ValueError(f"Unsupported collision_mode: {collision_mode}")

        self.num_rays = int(num_rays)
        self.max_range = float(max_range)
        self.collision_mode: CollisionMode = collision_mode
        self.headless = bool(headless)
        self.record_frames = bool(record_frames)

        self._ray_angles = np.linspace(0.0, 2.0 * math.pi, self.num_rays, endpoint=False)
        self.world: GridWorld = GridWorld()
        self.rng: np.random.Generator = np.random.default_rng(0)

        # Per-robot storage and vectorized kinematic arrays
        self._names: list[str] = []
        self._name_to_idx: dict[str, int] = {}
        self._embodiments: list[Embodiment] = []
        self._poses: np.ndarray = np.zeros((0, 3), dtype=np.float64)
        self._vels: np.ndarray = np.zeros((0, 3), dtype=np.float64)
        self._radii: np.ndarray = np.zeros((0,), dtype=np.float64)
        self._max_lin_speed: np.ndarray = np.zeros((0,), dtype=np.float64)
        self._max_ang_speed: np.ndarray = np.zeros((0,), dtype=np.float64)
        self._max_lin_accel: np.ndarray = np.zeros((0,), dtype=np.float64)
        self._max_ang_accel: np.ndarray = np.zeros((0,), dtype=np.float64)
        self._holonomic_mask: np.ndarray = np.zeros((0,), dtype=bool)
        self._joint_positions: list[dict[str, float]] = []
        self._joint_velocities: list[dict[str, float]] = []
        self._carrying: list[str | None] = []

        # Packed obstacle arrays for fast vectorized checks
        self._circle_xyr: np.ndarray = np.zeros((0, 3), dtype=np.float64)
        self._circle_names: list[str] = []
        self._rect_bounds: np.ndarray = np.zeros((0, 4), dtype=np.float64)
        self._rect_names: list[str] = []

        self._last_collisions: list[Collision] = []

        # Renderer state and optional visual overlays
        self._fig: Any = None
        self._ax: Any = None
        self._overlay_trails: Trails | None = None
        self._overlay_paths: dict[str, PlanPath] = {}
        self._overlay_tasks: list[Task] = []
        self.recorded_frames: list[np.ndarray] = []

    def reset(self, world: GridWorld | None = None, seed: int | None = None) -> None:
        """Reset 2D simulation world, clear spawned robots, and re-seed RNG."""
        self.world = world if world is not None else GridWorld()
        self.rng = np.random.default_rng(seed)

        self._names.clear()
        self._name_to_idx.clear()
        self._embodiments.clear()
        self._poses = np.zeros((0, 3), dtype=np.float64)
        self._vels = np.zeros((0, 3), dtype=np.float64)
        self._radii = np.zeros((0,), dtype=np.float64)
        self._max_lin_speed = np.zeros((0,), dtype=np.float64)
        self._max_ang_speed = np.zeros((0,), dtype=np.float64)
        self._max_lin_accel = np.zeros((0,), dtype=np.float64)
        self._max_ang_accel = np.zeros((0,), dtype=np.float64)
        self._holonomic_mask = np.zeros((0,), dtype=bool)
        self._joint_positions.clear()
        self._joint_velocities.clear()
        self._carrying.clear()
        self._last_collisions.clear()
        self.recorded_frames.clear()

        if self.world.circles:
            self._circle_xyr = np.array(
                [[c.x, c.y, c.radius] for c in self.world.circles],
                dtype=np.float64,
            )
            self._circle_names = [c.name for c in self.world.circles]
        else:
            self._circle_xyr = np.zeros((0, 3), dtype=np.float64)
            self._circle_names = []

        if self.world.rects:
            self._rect_bounds = np.array(
                [[r.x_min, r.y_min, r.x_max, r.y_max] for r in self.world.rects],
                dtype=np.float64,
            )
            self._rect_names = [r.name for r in self.world.rects]
        else:
            self._rect_bounds = np.zeros((0, 4), dtype=np.float64)
            self._rect_names = []

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn a robot with `embodiment` and unique `name` at `pose`."""
        if name in self._name_to_idx:
            raise ValueError(f"Robot '{name}' is already spawned in Sim2DBackend.")

        idx = len(self._names)
        self._names.append(name)
        self._name_to_idx[name] = idx
        self._embodiments.append(embodiment)

        wrapped_theta = math.atan2(math.sin(pose.theta), math.cos(pose.theta))
        self._poses = np.vstack([self._poses, np.array([[pose.x, pose.y, wrapped_theta]])])
        self._vels = np.vstack([self._vels, np.zeros((1, 3), dtype=np.float64)])
        self._radii = np.append(self._radii, embodiment.footprint_radius)
        self._max_lin_speed = np.append(self._max_lin_speed, embodiment.max_linear_speed)
        self._max_ang_speed = np.append(self._max_ang_speed, embodiment.max_angular_speed)
        self._max_lin_accel = np.append(self._max_lin_accel, embodiment.max_linear_accel)
        self._max_ang_accel = np.append(self._max_ang_accel, embodiment.max_angular_accel)
        self._holonomic_mask = np.append(self._holonomic_mask, embodiment.is_holonomic)

        j_pos: dict[str, float] = {}
        j_vel: dict[str, float] = {}
        for wj in embodiment.joint_map.wheel_joints:
            j_pos[wj] = 0.0
            j_vel[wj] = 0.0
        for aj in embodiment.joint_map.arm_joints:
            j_pos[aj] = 0.0
            j_vel[aj] = 0.0
        for gj in embodiment.joint_map.gripper_joints:
            j_pos[gj] = 0.0
            j_vel[gj] = 0.0

        self._joint_positions.append(j_pos)
        self._joint_velocities.append(j_vel)
        self._carrying.append(None)

    def set_overlay(
        self,
        trails: Trails | None = None,
        paths: dict[str, PlanPath] | None = None,
        tasks: list[Task] | None = None,
    ) -> None:
        """Configure optional overlays (pheromones, planned paths, tasks) for `render()`."""
        if trails is not None:
            self._overlay_trails = trails
        if paths is not None:
            self._overlay_paths = paths
        if tasks is not None:
            self._overlay_tasks = tasks

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Advance all spawned robots by `dt` seconds with vectorized kinematics and collisions."""
        if dt <= 0.0:
            raise ValueError(f"dt must be positive, got {dt}")
        n = len(self._names)
        if n == 0:
            self._last_collisions = []
            return

        target_vels = np.zeros((n, 3), dtype=np.float64)
        for name, cmd in commands.items():
            idx = self._name_to_idx.get(name)
            if idx is None:
                continue
            target_vels[idx, 0] = cmd.vx
            target_vels[idx, 1] = cmd.vy
            target_vels[idx, 2] = cmd.wz
            if cmd.arm_positions:
                for j_name, j_val in cmd.arm_positions.items():
                    self._joint_positions[idx][j_name] = float(j_val)
            if cmd.gripper is not None:
                for gj in self._embodiments[idx].joint_map.gripper_joints:
                    self._joint_positions[idx][gj] = float(cmd.gripper)

        # Enforce non-holonomic constraint (diff drive cannot command lateral vy)
        target_vels[~self._holonomic_mask, 1] = 0.0

        # Clamp linear speed norm and angular speed
        lin_norms = np.hypot(target_vels[:, 0], target_vels[:, 1])
        exceed_lin = lin_norms > self._max_lin_speed
        if np.any(exceed_lin):
            scale = np.ones(n, dtype=np.float64)
            scale[exceed_lin] = self._max_lin_speed[exceed_lin] / lin_norms[exceed_lin]
            target_vels[:, 0] *= scale
            target_vels[:, 1] *= scale

        target_vels[:, 2] = np.clip(target_vels[:, 2], -self._max_ang_speed, self._max_ang_speed)

        # Clamp linear and angular acceleration
        dv_xy = target_vels[:, :2] - self._vels[:, :2]
        dv_norms = np.hypot(dv_xy[:, 0], dv_xy[:, 1])
        max_dv = self._max_lin_accel * dt
        exceed_dv = dv_norms > max_dv
        if np.any(exceed_dv):
            dv_scale = np.ones(n, dtype=np.float64)
            dv_scale[exceed_dv] = max_dv[exceed_dv] / dv_norms[exceed_dv]
            dv_xy[:, 0] *= dv_scale
            dv_xy[:, 1] *= dv_scale

        self._vels[:, :2] += dv_xy
        max_dw = self._max_ang_accel * dt
        dw = np.clip(target_vels[:, 2] - self._vels[:, 2], -max_dw, max_dw)
        self._vels[:, 2] += dw

        # Re-enforce non-holonomic vy == 0
        self._vels[~self._holonomic_mask, 1] = 0.0

        # Midpoint (RK2) kinematic integration
        old_xy = self._poses[:, :2].copy()
        old_theta = self._poses[:, 2]
        new_theta = np.arctan2(
            np.sin(old_theta + self._vels[:, 2] * dt),
            np.cos(old_theta + self._vels[:, 2] * dt),
        )
        mid_theta = old_theta + 0.5 * self._vels[:, 2] * dt
        cos_t = np.cos(mid_theta)
        sin_t = np.sin(mid_theta)

        world_vx = self._vels[:, 0] * cos_t - self._vels[:, 1] * sin_t
        world_vy = self._vels[:, 0] * sin_t + self._vels[:, 1] * cos_t
        cand_xy = old_xy + np.column_stack((world_vx * dt, world_vy * dt))

        # Detect collisions at candidate positions and apply collision response
        collisions, collided_mask = self._detect_all_collisions(cand_xy)
        self._last_collisions = collisions

        if np.any(collided_mask) and self.collision_mode != "none":
            if self.collision_mode == "stop":
                cand_xy[collided_mask] = old_xy[collided_mask]
                self._vels[collided_mask, 0] = 0.0
                self._vels[collided_mask, 1] = 0.0
            elif self.collision_mode == "slide":
                for c_idx in np.flatnonzero(collided_mask):
                    # Try X-only slide
                    try_x = cand_xy.copy()
                    try_x[c_idx, 1] = old_xy[c_idx, 1]
                    _, mask_x = self._detect_all_collisions(try_x)
                    if not mask_x[c_idx]:
                        cand_xy[c_idx] = try_x[c_idx]
                        continue
                    # Try Y-only slide
                    try_y = cand_xy.copy()
                    try_y[c_idx, 0] = old_xy[c_idx, 0]
                    _, mask_y = self._detect_all_collisions(try_y)
                    if not mask_y[c_idx]:
                        cand_xy[c_idx] = try_y[c_idx]
                        continue
                    # Revert if both axes blocked
                    cand_xy[c_idx] = old_xy[c_idx]
                    self._vels[c_idx, 0] = 0.0
                    self._vels[c_idx, 1] = 0.0

        self._poses[:, :2] = cand_xy
        self._poses[:, 2] = new_theta

        # Update carried world objects if any robot is carrying an object
        if any(c is not None for c in self._carrying):
            for idx, carried_id in enumerate(self._carrying):
                if carried_id is not None:
                    for obj in self.world.objects:
                        if obj.id == carried_id:
                            obj.x = float(self._poses[idx, 0])
                            obj.y = float(self._poses[idx, 1])

    def _detect_all_collisions(
        self,
        xy: np.ndarray,
    ) -> tuple[list[Collision], np.ndarray]:
        """Vectorized collision check for all robots at candidate `xy` `(N, 2)`."""
        n = len(self._names)
        collided = np.zeros(n, dtype=bool)
        collisions: list[Collision] = []
        r = self._radii

        # 1. World boundaries
        wall_hit = (
            (xy[:, 0] - r < 0.0)
            | (xy[:, 0] + r > self.world.width)
            | (xy[:, 1] - r < 0.0)
            | (xy[:, 1] + r > self.world.height)
        )
        for idx in np.flatnonzero(wall_hit):
            collided[idx] = True
            collisions.append(
                Collision(
                    entity_a=self._names[idx],
                    entity_b="wall",
                    position=(float(xy[idx, 0]), float(xy[idx, 1])),
                    kind="robot_obstacle",
                )
            )

        # 2. Circular obstacles (N, C)
        if self._circle_xyr.shape[0] > 0:
            dx = xy[:, None, 0] - self._circle_xyr[None, :, 0]
            dy = xy[:, None, 1] - self._circle_xyr[None, :, 1]
            min_dist = r[:, None] + self._circle_xyr[None, :, 2]
            c_hits = (dx * dx + dy * dy) < (min_dist * min_dist)
            robot_idxs, circle_idxs = np.nonzero(c_hits)
            for r_idx, c_idx in zip(robot_idxs, circle_idxs, strict=False):
                collided[r_idx] = True
                collisions.append(
                    Collision(
                        entity_a=self._names[int(r_idx)],
                        entity_b=self._circle_names[int(c_idx)],
                        position=(float(xy[r_idx, 0]), float(xy[r_idx, 1])),
                        kind="robot_obstacle",
                    )
                )

        # 3. Rectangular obstacles (N, R)
        if self._rect_bounds.shape[0] > 0:
            clamped_x = np.clip(
                xy[:, None, 0],
                self._rect_bounds[None, :, 0],
                self._rect_bounds[None, :, 2],
            )
            clamped_y = np.clip(
                xy[:, None, 1],
                self._rect_bounds[None, :, 1],
                self._rect_bounds[None, :, 3],
            )
            dx = xy[:, None, 0] - clamped_x
            dy = xy[:, None, 1] - clamped_y
            r_hits = (dx * dx + dy * dy) < (r[:, None] ** 2)
            robot_idxs, rect_idxs = np.nonzero(r_hits)
            for r_idx, rect_idx in zip(robot_idxs, rect_idxs, strict=False):
                collided[r_idx] = True
                collisions.append(
                    Collision(
                        entity_a=self._names[int(r_idx)],
                        entity_b=self._rect_names[int(rect_idx)],
                        position=(
                            float(clamped_x[r_idx, rect_idx]),
                            float(clamped_y[r_idx, rect_idx]),
                        ),
                        kind="robot_obstacle",
                    )
                )

        # 4. Pairwise robot-robot collisions (N, N)
        if n > 1:
            dx = xy[:, None, 0] - xy[None, :, 0]
            dy = xy[:, None, 1] - xy[None, :, 1]
            dist_sq = dx * dx + dy * dy
            min_r = r[:, None] + r[None, :]
            pair_hits = np.triu(dist_sq < (min_r * min_r), k=1)
            idxs_a, idxs_b = np.nonzero(pair_hits)
            for ia, ib in zip(idxs_a, idxs_b, strict=False):
                collided[ia] = True
                collided[ib] = True
                mid_x = 0.5 * float(xy[ia, 0] + xy[ib, 0])
                mid_y = 0.5 * float(xy[ia, 1] + xy[ib, 1])
                collisions.append(
                    Collision(
                        entity_a=self._names[int(ia)],
                        entity_b=self._names[int(ib)],
                        position=(mid_x, mid_y),
                        kind="robot_robot",
                    )
                )

        return collisions, collided

    def get_state(self, name: str) -> AntState:
        """Return current pose, velocity, and joint state for robot `name`."""
        idx = self._name_to_idx.get(name)
        if idx is None:
            raise KeyError(f"Unknown robot '{name}' in Sim2DBackend.")
        emb = self._embodiments[idx]
        vx = float(self._vels[idx, 0])
        vy = float(self._vels[idx, 1])
        wz = float(self._vels[idx, 2])
        if emb.joint_map.wheel_joints:
            w_vels = emb.body_to_wheel_velocities(vx, vy, wz)
            for j_idx, wj in enumerate(emb.joint_map.wheel_joints):
                if j_idx < len(w_vels):
                    self._joint_velocities[idx][wj] = float(w_vels[j_idx])
        return AntState(
            name=name,
            pose=Pose(
                x=float(self._poses[idx, 0]),
                y=float(self._poses[idx, 1]),
                theta=float(self._poses[idx, 2]),
            ),
            vx=vx,
            vy=vy,
            wz=wz,
            joint_positions=dict(self._joint_positions[idx]),
            joint_velocities=dict(self._joint_velocities[idx]),
            carrying=self._carrying[idx],
        )

    def set_carrying(self, name: str, object_id: str | None) -> None:
        """Set or clear the object id currently carried by robot `name`."""
        idx = self._name_to_idx.get(name)
        if idx is None:
            raise KeyError(f"Unknown robot '{name}' in Sim2DBackend.")
        self._carrying[idx] = object_id

    def get_observation(self, name: str) -> Observation:
        """Compute vectorized N-ray range scan for robot `name`."""
        idx = self._name_to_idx.get(name)
        if idx is None:
            raise KeyError(f"Unknown robot '{name}' in Sim2DBackend.")

        ox = float(self._poses[idx, 0])
        oy = float(self._poses[idx, 1])
        theta = float(self._poses[idx, 2])

        world_angles = theta + self._ray_angles
        dx = np.cos(world_angles)
        dy = np.sin(world_angles)
        ranges = np.full(self.num_rays, self.max_range, dtype=np.float64)

        # 1. World boundary wall intersections
        with np.errstate(divide="ignore", invalid="ignore"):
            tx0 = np.where(dx < -1e-12, -ox / dx, np.inf)
            txw = np.where(dx > 1e-12, (self.world.width - ox) / dx, np.inf)
            ty0 = np.where(dy < -1e-12, -oy / dy, np.inf)
            tyh = np.where(dy > 1e-12, (self.world.height - oy) / dy, np.inf)

        wall_t = np.minimum(np.minimum(tx0, txw), np.minimum(ty0, tyh))
        wall_t = np.where(wall_t > 0.0, wall_t, np.inf)
        ranges = np.minimum(ranges, wall_t)

        # 2. Circular obstacles + other robots
        other_mask = np.arange(len(self._names)) != idx
        if np.any(other_mask):
            other_circles = np.column_stack((self._poses[other_mask, :2], self._radii[other_mask]))
            all_circles = (
                np.vstack((self._circle_xyr, other_circles))
                if self._circle_xyr.shape[0] > 0
                else other_circles
            )
        else:
            all_circles = self._circle_xyr

        if all_circles.shape[0] > 0:
            # Vectorized ray-circle intersection: (R_rays, M_circles)
            fx = all_circles[:, 0] - ox
            fy = all_circles[:, 1] - oy
            cr = all_circles[:, 2]
            proj = dx[:, None] * fx[None, :] + dy[:, None] * fy[None, :]
            perp_sq = (fx[None, :] ** 2 + fy[None, :] ** 2) - proj**2
            rad_sq = cr[None, :] ** 2
            hit_mask = (proj > 0.0) & (perp_sq <= rad_sq)
            delta = np.sqrt(np.maximum(0.0, rad_sq - perp_sq))
            t_circle = np.where(hit_mask, np.maximum(0.0, proj - delta), np.inf)
            ranges = np.minimum(ranges, np.min(t_circle, axis=1))

        # 3. Rectangular obstacles (vectorized slab intersection)
        if self._rect_bounds.shape[0] > 0:
            with np.errstate(divide="ignore", invalid="ignore"):
                inv_dx = np.where(np.abs(dx) > 1e-12, 1.0 / dx, np.copysign(1e12, dx))
                inv_dy = np.where(np.abs(dy) > 1e-12, 1.0 / dy, np.copysign(1e12, dy))

            tx1 = (self._rect_bounds[None, :, 0] - ox) * inv_dx[:, None]
            tx2 = (self._rect_bounds[None, :, 2] - ox) * inv_dx[:, None]
            ty1 = (self._rect_bounds[None, :, 1] - oy) * inv_dy[:, None]
            ty2 = (self._rect_bounds[None, :, 3] - oy) * inv_dy[:, None]

            t_enter = np.maximum(np.minimum(tx1, tx2), np.minimum(ty1, ty2))
            t_exit = np.minimum(np.maximum(tx1, tx2), np.maximum(ty1, ty2))
            hit_rect = (t_exit >= np.maximum(0.0, t_enter)) & (t_exit > 0.0)
            t_rect = np.where(hit_rect, np.maximum(0.0, t_enter), np.inf)
            ranges = np.minimum(ranges, np.min(t_rect, axis=1))

        return Observation(
            ranges=ranges,
            ray_angles=self._ray_angles.copy(),
            max_range=self.max_range,
            image=None,
        )

    def check_collisions(self) -> list[Collision]:
        """Return all robot-obstacle and robot-robot collisions from the latest step."""
        return list(self._last_collisions)

    def render_frame(self) -> np.ndarray:
        """Render the current 2D scene to an RGB `(H, W, 3)` uint8 numpy array."""
        if self.headless:
            matplotlib.use("Agg", force=False)

        if self._fig is None or self._ax is None:
            self._fig, self._ax = plt.subplots(figsize=(7.5, 6.0), dpi=100)

        ax = self._ax
        ax.clear()
        ax.set_xlim(0.0, self.world.width)
        ax.set_ylim(0.0, self.world.height)
        ax.set_aspect("equal")
        ax.set_xlabel("x (m)")
        ax.set_ylabel("y (m)")
        ax.set_title("Anthill sim2d")

        # 1. Pheromone heatmap overlay
        if self._overlay_trails is not None and np.any(self._overlay_trails.pheromones > 0.0):
            ax.imshow(
                self._overlay_trails.pheromones,
                origin="lower",
                extent=(0.0, self.world.width, 0.0, self.world.height),
                cmap="YlOrBr",
                alpha=0.45,
                 zorder=1,
            )

        # 2. Obstacles
        for r in self.world.rects:
            rect_patch = mpatches.Rectangle(
                (r.x_min, r.y_min),
                r.x_max - r.x_min,
                r.y_max - r.y_min,
                facecolor="#3A4048",
                edgecolor="#1A1D20",
                linewidth=1.2,
                zorder=2,
            )
            ax.add_patch(rect_patch)

        for c in self.world.circles:
            circ_patch = mpatches.Circle(
                (c.x, c.y),
                c.radius,
                facecolor="#4A525D",
                edgecolor="#1A1D20",
                linewidth=1.2,
                zorder=2,
            )
            ax.add_patch(circ_patch)

        # 3. Tasks and WorldObjects
        for task in self._overlay_tasks:
            color = (
                "#2ECC71"
                if task.status == TaskStatus.COMPLETED
                else ("#F39C12" if task.status == TaskStatus.IN_PROGRESS else "#E74C3C")
            )
            ax.plot(task.goal[0], task.goal[1], marker="x", markersize=8, color=color, zorder=3)

        for obj in self.world.objects:
            if obj.carried_by is None:
                obj_patch = mpatches.Circle(
                    (obj.x, obj.y),
                    obj.radius,
                    facecolor="#FF8C00",
                    edgecolor="#1A1D20",
                    zorder=3,
                )
                ax.add_patch(obj_patch)

        # 4. Planned paths
        for path in self._overlay_paths.values():
            if len(path) >= 2:
                px = [pt[0] for pt in path]
                py = [pt[1] for pt in path]
                ax.plot(px, py, linestyle="--", linewidth=1.2, color="#00A8E8", alpha=0.8, zorder=3)

        # 5. Robots with heading vectors
        for idx, name in enumerate(self._names):
            rx, ry, rtheta = self._poses[idx]
            rad = self._radii[idx]
            bot_patch = mpatches.Circle(
                (rx, ry),
                rad,
                facecolor="#00B4D8" if self._holonomic_mask[idx] else "#9B5DE5",
                edgecolor="#03045E",
                linewidth=1.5,
                zorder=4,
            )
            ax.add_patch(bot_patch)
            hx = rx + rad * 1.25 * math.cos(rtheta)
            hy = ry + rad * 1.25 * math.sin(rtheta)
            ax.plot([rx, hx], [ry, hy], color="#03045E", linewidth=1.8, zorder=5)
            ax.text(rx, ry + rad + 0.08, name, fontsize=7, ha="center", va="bottom", zorder=6)

        self._fig.canvas.draw()
        buf = np.asarray(self._fig.canvas.buffer_rgba(), dtype=np.uint8)
        rgb = buf[:, :, :3].copy()
        if self.record_frames:
            self.recorded_frames.append(rgb)
        return rgb

    def render(self) -> None:
        """Render the current scene and display window if not headless."""
        self.render_frame()
        if not self.headless:
            plt.pause(0.001)

    def save_frame(self, path: str | Path) -> Path:
        """Render and save the current scene to an image file (PNG/JPG)."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        rgb = self.render_frame()
        Image.fromarray(rgb).save(out)
        return out

    def save_gif(self, path: str | Path, fps: int = 20) -> Path:
        """Save recorded frames (`record_frames=True`) as an animated GIF."""
        if not self.recorded_frames:
            self.render_frame()
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        pil_frames = [Image.fromarray(f) for f in self.recorded_frames]
        duration_ms = max(10, int(1000 / max(1, fps)))
        pil_frames[0].save(
            out,
            save_all=True,
            append_images=pil_frames[1:],
            duration=duration_ms,
            loop=0,
        )
        return out

    def close(self) -> None:
        """Close the Matplotlib figure if open."""
        if self._fig is not None:
            plt.close(self._fig)
            self._fig = None
            self._ax = None
