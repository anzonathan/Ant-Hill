"""MuJoCo 3D physics backend (Milestone 6).

Importing this module never requires `mujoco` to be installed. Selecting or
instantiating `MuJoCoBackend` without `mujoco` installed raises a clear
ImportError with installation instructions.
"""

from __future__ import annotations

import importlib
import importlib.util
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from anthill.backends.mjcf import build_scene_xml, xml_name
from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose
from anthill.worlds.grid import GridWorld


def is_mujoco_available() -> bool:
    """Return True if the `mujoco` Python package is installed."""
    return importlib.util.find_spec("mujoco") is not None


class _SimpleViewer:
    """Simple GLFW-based viewer for MuJoCo 3.1.x (no mujoco.viewer module)."""

    def __init__(self, model: Any, data: Any) -> None:
        import glfw
        import mujoco

        self.model = model
        self.data = data
        self._mujoco = mujoco
        self._glfw = glfw

        if not glfw.init():
            raise RuntimeError("Failed to initialize GLFW")

        self.window = glfw.create_window(1280, 720, "Anthill MuJoCo", None, None)
        if not self.window:
            glfw.terminate()
            raise RuntimeError("Failed to create GLFW window")

        glfw.make_context_current(self.window)
        glfw.swap_interval(1)

        self.scene = mujoco.MjvScene(model, maxgeom=10000)
        self.camera = mujoco.MjvCamera()
        self.option = mujoco.MjvOption()
        self.context = mujoco.MjrContext(model, mujoco.mjtFontScale.mjFONTSCALE_150)

        # Set default camera
        self.camera.azimuth = 90
        self.camera.elevation = -30
        self.camera.distance = 8.0
        self.camera.lookat[:] = [model.stat.center[0], model.stat.center[1], 0.5]

    def sync(self) -> None:
        """Update the viewer with current simulation state."""
        glfw = self._glfw
        mujoco = self._mujoco

        if glfw.window_should_close(self.window):
            return

        width, height = glfw.get_framebuffer_size(self.window)
        viewport = mujoco.MjrRect(0, 0, width, height)

        mujoco.mjv_updateScene(
            self.model, self.data, self.option, None, self.camera,
            mujoco.mjtCatBit.mjCAT_ALL, self.scene
        )
        mujoco.mjr_render(viewport, self.scene, self.context)

        glfw.swap_buffers(self.window)
        glfw.poll_events()

    def close(self) -> None:
        """Close the viewer window."""
        if self.window:
            self._glfw.destroy_window(self.window)
            self.window = None
        self._glfw.terminate()


@dataclass
class _Robot:
    embodiment: Embodiment
    name: str
    pose: Pose
    sanitized: str
    carrying: str | None = None
    joint_qpos: dict[str, int] = field(default_factory=dict)
    joint_dof: dict[str, int] = field(default_factory=dict)
    # Arm/gripper joint -> angle it is held at. The arm has no actuators, so without
    # this hold its links fall under gravity and swing as the base moves.
    joint_hold: dict[str, float] = field(default_factory=dict)


class MuJoCoBackend:
    """3D rigid-body physics backend powered by the official `mujoco` package."""

    def __init__(
        self,
        substeps: int = 5,
        headless: bool = True,
        key_callback: Callable[[int], None] | None = None,
    ) -> None:
        if not is_mujoco_available():
            raise ImportError(
                "MuJoCo backend selected, but 'mujoco' is not installed. "
                "Install it with: uv sync --extra mujoco (or pip install -e \".[mujoco]\")"
            )
        if substeps <= 0:
            raise ValueError("substeps must be positive.")
        self.substeps = substeps
        self.headless = headless
        # Called with a GLFW key code on each key press in the viewer (see anthill.control).
        self.key_callback = key_callback
        self.world: GridWorld = GridWorld()
        self.seed: int | None = None
        self.model: Any = None
        self.data: Any = None
        self.viewer: Any = None
        self._robots: dict[str, _Robot] = {}
        self._geom_entities: dict[int, tuple[str, bool]] = {}
        self._ray_angles = np.linspace(0.0, 2.0 * math.pi, 16, endpoint=False)
        self.max_range = 6.0

    def _mujoco(self) -> Any:
        if "mujoco" not in sys.modules:
            importlib.import_module("mujoco")
        return sys.modules["mujoco"]

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Reset MuJoCo simulation scene."""
        self.world = world if isinstance(world, GridWorld) else GridWorld()
        self.seed = seed
        self._robots.clear()
        self.model = None
        self.data = None
        self.viewer = None
        self._needs_build = False

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn a robot model into the MuJoCo scene."""
        if name in self._robots:
            raise ValueError(f"Robot '{name}' is already spawned in MuJoCoBackend.")
        self._robots[name] = _Robot(
            embodiment=embodiment,
            name=name,
            pose=pose,
            sanitized=xml_name(name),
        )
        # Built on first use, so spawning N robots compiles the scene once, not N times.
        self._needs_build = True

    def _ensure_model(self) -> None:
        if getattr(self, "_needs_build", False):
            self._needs_build = False
            self._build_model()

    def _build_model(self) -> None:
        mujoco = self._mujoco()
        robots = [
            (robot.embodiment, robot.sanitized, robot.pose)
            for robot in self._robots.values()
        ]
        xml = build_scene_xml(self.world, robots)
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        self.viewer = None
        self._geom_entities.clear()

        for robot in self._robots.values():
            free_joint = self.model.joint(f"{robot.sanitized}_free")
            qpos_adr = int(np.atleast_1d(free_joint.qposadr)[0])
            z = robot.embodiment.footprint_radius + 0.02
            half = robot.pose.theta / 2.0
            self.data.qpos[qpos_adr : qpos_adr + 7] = np.array(
                [
                    robot.pose.x,
                    robot.pose.y,
                    z,
                    math.cos(half),
                    0.0,
                    0.0,
                    math.sin(half),
                ]
            )
            robot.joint_qpos.clear()
            robot.joint_dof.clear()
            robot.joint_hold.clear()
            joints = (
                *robot.embodiment.joint_map.wheel_joints,
                *robot.embodiment.joint_map.arm_joints,
                *robot.embodiment.joint_map.gripper_joints,
            )
            for joint_name in joints:
                joint = self.model.joint(f"{robot.sanitized}_{xml_name(joint_name)}")
                robot.joint_qpos[joint_name] = int(np.atleast_1d(joint.qposadr)[0])
                robot.joint_dof[joint_name] = int(np.atleast_1d(joint.dofadr)[0])
            held = (
                *robot.embodiment.joint_map.arm_joints,
                *robot.embodiment.joint_map.gripper_joints,
            )
            for joint_name in held:
                robot.joint_hold[joint_name] = float(self.data.qpos[robot.joint_qpos[joint_name]])

            base_geom = mujoco.mj_name2id(
                self.model, mujoco.mjtObj.mjOBJ_GEOM, f"{robot.sanitized}_base"
            )
            if base_geom >= 0:
                self._geom_entities[int(base_geom)] = (robot.name, True)
            for joint_name in joints:
                geom_name = f"{robot.sanitized}_{xml_name(joint_name)}_geom"
                geom_id = mujoco.mj_name2id(
                    self.model, mujoco.mjtObj.mjOBJ_GEOM, geom_name
                )
                if geom_id >= 0:
                    self._geom_entities[int(geom_id)] = (robot.name, True)

        for circle in self.world.circles:
            geom_id = mujoco.mj_name2id(
                self.model,
                mujoco.mjtObj.mjOBJ_GEOM,
                xml_name(f"obstacle_{circle.name}"),
            )
            if geom_id >= 0:
                self._geom_entities[int(geom_id)] = (circle.name, False)
        for rect in self.world.rects:
            geom_id = mujoco.mj_name2id(
                self.model,
                mujoco.mjtObj.mjOBJ_GEOM,
                xml_name(f"obstacle_{rect.name}"),
            )
            if geom_id >= 0:
                self._geom_entities[int(geom_id)] = (rect.name, False)
        for wall in ("wall_west", "wall_east", "wall_south", "wall_north"):
            geom_id = mujoco.mj_name2id(
                self.model, mujoco.mjtObj.mjOBJ_GEOM, wall
            )
            if geom_id >= 0:
                self._geom_entities[int(geom_id)] = (wall, False)

        mujoco.mj_forward(self.model, self.data)

    @staticmethod
    def _yaw_from_quat(qpos: np.ndarray, adr: int) -> float:
        qw, qx, qy, qz = qpos[adr + 3 : adr + 7]
        siny_cosp = 2.0 * (qw * qz + qx * qy)
        cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
        return math.atan2(siny_cosp, cosy_cosp)

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Step MuJoCo physics for `dt` seconds."""
        if dt <= 0.0:
            raise ValueError(f"dt must be positive, got {dt}")
        self._ensure_model()
        if self.model is None or self.data is None:
            return
        mujoco = self._mujoco()
        n_steps = max(1, int(round(dt / float(self.model.opt.timestep))))

        for _ in range(n_steps):
            for name, robot in self._robots.items():
                cmd = commands.get(name)
                if cmd is None:
                    continue
                free_joint = self.model.joint(f"{robot.sanitized}_free")
                qpos_adr = int(np.atleast_1d(free_joint.qposadr)[0])
                dof_adr = int(np.atleast_1d(free_joint.dofadr)[0])
                theta = self._yaw_from_quat(self.data.qpos, qpos_adr)
                vy = 0.0 if not robot.embodiment.is_holonomic else cmd.vy
                vx = cmd.vx
                world_vx = vx * math.cos(theta) - vy * math.sin(theta)
                world_vy = vx * math.sin(theta) + vy * math.cos(theta)
                self.data.qvel[dof_adr : dof_adr + 6] = np.array(
                    [world_vx, world_vy, 0.0, 0.0, 0.0, cmd.wz]
                )
                if cmd.arm_positions:
                    for joint_name, value in cmd.arm_positions.items():
                        if joint_name in robot.joint_hold:
                            robot.joint_hold[joint_name] = float(value)
                if cmd.gripper is not None:
                    for joint_name in robot.embodiment.joint_map.gripper_joints:
                        if joint_name in robot.joint_hold:
                            robot.joint_hold[joint_name] = float(cmd.gripper)
            self._hold_joints()
            mujoco.mj_step(self.model, self.data)
        self._hold_joints()

    def _hold_joints(self) -> None:
        """Pin every arm/gripper joint at its held angle with zero velocity.

        The joints are passive hinges (no actuators), so this kinematic hold is what
        keeps the arm rigid while the base drives. Commands move the held angle.
        """
        assert self.data is not None
        for robot in self._robots.values():
            for joint_name, angle in robot.joint_hold.items():
                self.data.qpos[robot.joint_qpos[joint_name]] = angle
                self.data.qvel[robot.joint_dof[joint_name]] = 0.0

    def get_state(self, name: str) -> AntState:
        """Return base pose and joint state for robot `name`."""
        self._ensure_model()
        robot = self._robots.get(name)
        if robot is None or self.model is None or self.data is None:
            raise KeyError(f"Unknown robot '{name}' in MuJoCoBackend.")
        free_joint = self.model.joint(f"{robot.sanitized}_free")
        qpos_adr = int(np.atleast_1d(free_joint.qposadr)[0])
        dof_adr = int(np.atleast_1d(free_joint.dofadr)[0])
        pose = Pose(
            x=float(self.data.qpos[qpos_adr]),
            y=float(self.data.qpos[qpos_adr + 1]),
            theta=self._yaw_from_quat(self.data.qpos, qpos_adr),
        )
        joint_positions = {
            joint_name: float(self.data.qpos[adr])
            for joint_name, adr in robot.joint_qpos.items()
        }
        joint_velocities = {
            joint_name: float(self.data.qvel[adr])
            for joint_name, adr in robot.joint_dof.items()
        }
        return AntState(
            name=name,
            pose=pose,
            vx=float(self.data.qvel[dof_adr]),
            vy=float(self.data.qvel[dof_adr + 1]),
            wz=float(self.data.qvel[dof_adr + 5]),
            joint_positions=joint_positions,
            joint_velocities=joint_velocities,
            carrying=robot.carrying,
        )

    def get_observation(self, name: str) -> Observation:
        """Return raycast ranges using `mujoco.mj_ray` for robot `name`."""
        self._ensure_model()
        robot = self._robots.get(name)
        if robot is None or self.model is None or self.data is None:
            raise KeyError(f"Unknown robot '{name}' in MuJoCoBackend.")
        mujoco = self._mujoco()
        state = self.get_state(name)
        pnt = np.array([state.pose.x, state.pose.y, robot.embodiment.footprint_radius + 0.02])
        obstacle_groups = np.array([1, 0, 0, 0, 0, 0], dtype=np.uint8)
        ranges = np.full(len(self._ray_angles), self.max_range, dtype=np.float64)
        # mj_ray writes the hit geom id into this array (required since mujoco 3.x).
        geomid = np.zeros(1, dtype=np.int32)
        # Rays start inside the robot, so skip its own geoms: bodyexclude covers the root
        # body, and hits on child bodies (wheels, arm links) are stepped past below.
        root_body = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_BODY, robot.sanitized)
        for idx, angle in enumerate(self._ray_angles):
            world_angle = state.pose.theta + float(angle)
            # Unit vector: mj_ray returns distance in multiples of |vec|, so this gives metres.
            vec = np.array([math.cos(world_angle), math.sin(world_angle), 0.0])
            travelled = 0.0
            start = pnt.copy()
            for _ in range(8):
                dist = mujoco.mj_ray(
                    self.model, self.data, start, vec, obstacle_groups, 1, root_body, geomid
                )
                if dist < 0.0:
                    break
                hit_body = int(self.model.geom_bodyid[geomid[0]])
                if root_body < 0 or int(self.model.body_rootid[hit_body]) != root_body:
                    ranges[idx] = min(self.max_range, travelled + float(dist))
                    break
                step = float(dist) + 1e-4
                travelled += step
                start = start + vec * step
        return Observation(
            ranges=ranges,
            ray_angles=self._ray_angles.copy(),
            max_range=self.max_range,
            image=None,
        )

    def check_collisions(self) -> list[Collision]:
        """Return contacts involving robots from `MjData.contact`."""
        self._ensure_model()
        if self.model is None or self.data is None:
            return []
        collisions: list[Collision] = []
        seen: set[tuple[str, str, str]] = set()
        for contact in self.data.contact:
            entity_a = self._geom_entities.get(int(contact.geom1))
            entity_b = self._geom_entities.get(int(contact.geom2))
            if entity_a is None or entity_b is None:
                continue
            name_a, robot_a = entity_a
            name_b, robot_b = entity_b
            if robot_a and robot_b and name_a == name_b:
                continue
            if not robot_a and not robot_b:
                continue
            kind = "robot_robot" if robot_a and robot_b else "robot_obstacle"
            if not robot_a:
                name_a, name_b = name_b, name_a
            key = (name_a, name_b, kind)
            if key in seen:
                continue
            seen.add(key)
            collisions.append(
                Collision(
                    entity_a=name_a,
                    entity_b=name_b,
                    position=(float(contact.pos[0]), float(contact.pos[1])),
                    kind=kind,
                )
            )
        return collisions

    def set_carrying(self, name: str, object_id: str | None) -> None:
        """Set or clear the object id currently carried by robot `name`."""
        robot = self._robots.get(name)
        if robot is None:
            raise KeyError(f"Unknown robot '{name}' in MuJoCoBackend.")
        robot.carrying = object_id

    def render(self) -> None:
        """Sync passive MuJoCo viewer or offscreen renderer."""
        self._ensure_model()
        if self.headless or self.model is None or self.data is None:
            return
        if self.viewer is None:
            mujoco = self._mujoco()
            # Try different viewer APIs for compatibility
            if hasattr(mujoco, "viewer"):
                self.viewer = mujoco.viewer.launch_passive(
                    self.model, self.data, key_callback=self.key_callback
                )
            else:
                # Fallback for older mujoco versions - use glfw viewer
                try:
                    import mujoco.glfw as glfw_viewer
                    self.viewer = glfw_viewer.launch_passive(self.model, self.data)
                except (ImportError, AttributeError):
                    # Last resort: try mujoco_viewer package
                    try:
                        import mujoco_viewer
                        self.viewer = mujoco_viewer.MujocoViewer(self.model, self.data)
                    except ImportError:
                        print("Warning: No MuJoCo viewer available. Install mujoco-python-viewer.")
                        self.headless = True
                        return
        if hasattr(self.viewer, "sync"):
            self.viewer.sync()
        elif hasattr(self.viewer, "render"):
            self.viewer.render()

    def close(self) -> None:
        """Close MuJoCo viewer and release context."""
        if self.viewer is not None:
            self.viewer.close()
        self.viewer = None
        self.data = None
        self.model = None
        self._robots.clear()
        self._geom_entities.clear()


__all__ = ["MuJoCoBackend", "is_mujoco_available"]
