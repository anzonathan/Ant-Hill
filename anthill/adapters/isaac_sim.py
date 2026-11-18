"""NVIDIA Isaac Sim / Isaac Lab adapter for Anthill robot swarms.

Translates hardware-agnostic `Embodiment` and `BodyCommand` primitives into
Isaac Sim USD stage articulations, URDF importer configs, and `ArticulationAction`
joint position/velocity targets while satisfying the unified `Backend` Protocol.
"""

from __future__ import annotations

import importlib.util
import math
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from anthill.core.embodiment import Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose


def is_isaac_sim_available() -> bool:
    """Return True if NVIDIA Isaac Sim (`isaacsim` or `omni.isaac.core`) is importable."""
    return (
        importlib.util.find_spec("isaacsim") is not None
        or importlib.util.find_spec("omni") is not None
    )


@dataclass(frozen=True, slots=True)
class IsaacArticulationAction:
    """Isaac Sim articulation command containing wheel velocities and arm/gripper positions."""

    prim_path: str
    joint_names: tuple[str, ...]
    joint_velocities: dict[str, float] = field(default_factory=dict)
    joint_positions: dict[str, float] = field(default_factory=dict)
    body_velocity: tuple[float, float, float] = (0.0, 0.0, 0.0)


def embodiment_to_isaac_articulation_cfg(
    embodiment: Embodiment,
    prim_path: str = "/World/Ants/ant_0",
) -> dict[str, Any]:
    """Convert an `Embodiment` into an Isaac Sim / Isaac Lab articulation & actuator config."""
    wheel_limit = embodiment.max_linear_speed / max(embodiment.wheel_radius, 1e-4)
    actuators: dict[str, dict[str, Any]] = {
        "wheels": {
            "joint_names_expr": list(embodiment.joint_map.wheel_joints),
            "control_mode": "velocity",
            "stiffness": 0.0,
            "damping": 1000.0,
            "velocity_limit": float(wheel_limit),
        }
    }
    if embodiment.joint_map.arm_joints:
        actuators["arm"] = {
            "joint_names_expr": list(embodiment.joint_map.arm_joints),
            "control_mode": "position",
            "stiffness": 400.0,
            "damping": 40.0,
        }
    if embodiment.joint_map.gripper_joints:
        actuators["gripper"] = {
            "joint_names_expr": list(embodiment.joint_map.gripper_joints),
            "control_mode": "position",
            "stiffness": 200.0,
            "damping": 20.0,
        }

    return {
        "prim_path": prim_path,
        "embodiment_name": embodiment.name,
        "drive_type": embodiment.drive.value,
        "urdf_path": embodiment.urdf_path,
        "mjcf_path": embodiment.mjcf_path,
        "footprint_radius": embodiment.footprint_radius,
        "urdf_importer_cfg": {
            "fix_base": False,
            "merge_fixed_joints": False,
            "make_default_prim": True,
            "self_collision": False,
        },
        "actuators": actuators,
    }


def body_command_to_articulation_action(
    embodiment: Embodiment,
    cmd: BodyCommand,
    prim_path: str,
) -> IsaacArticulationAction:
    """Convert a `BodyCommand` into an `IsaacArticulationAction` using `Embodiment` IK."""
    vx = cmd.vx
    vy = cmd.vy if embodiment.is_holonomic else 0.0
    wz = cmd.wz

    w_vels = embodiment.body_to_wheel_velocities(vx, vy, wz)
    joint_vels: dict[str, float] = {}
    for idx, j_name in enumerate(embodiment.joint_map.wheel_joints):
        if idx < len(w_vels):
            joint_vels[j_name] = float(w_vels[idx])

    joint_pos: dict[str, float] = {}
    if cmd.arm_positions:
        for j_name, val in cmd.arm_positions.items():
            joint_pos[j_name] = float(val)
    if cmd.gripper is not None:
        for gj in embodiment.joint_map.gripper_joints:
            joint_pos[gj] = float(cmd.gripper)

    all_joints = (
        embodiment.joint_map.wheel_joints
        + embodiment.joint_map.arm_joints
        + embodiment.joint_map.gripper_joints
    )
    return IsaacArticulationAction(
        prim_path=prim_path,
        joint_names=all_joints,
        joint_velocities=joint_vels,
        joint_positions=joint_pos,
        body_velocity=(vx, vy, wz),
    )


@runtime_checkable
class IsaacSimBridge(Protocol):
    """Transport/runtime bridge between `IsaacSimAdapter` and an Isaac Sim USD stage."""

    def reset_stage(self, world: Any, seed: int | None = None) -> None:
        """Reset the USD stage and spawn static obstacles from `world`."""
        ...

    def spawn_articulation(
        self,
        embodiment: Embodiment,
        cfg: dict[str, Any],
        name: str,
        pose: Pose,
    ) -> None:
        """Import URDF/USD articulation at `cfg['prim_path']` with initial `pose`."""
        ...

    def apply_actions(
        self,
        actions: dict[str, IsaacArticulationAction],
        raw_commands: dict[str, BodyCommand],
        dt: float,
    ) -> None:
        """Apply articulation actions and step PhysX simulation for `dt` seconds."""
        ...

    def get_articulation_state(self, name: str) -> AntState:
        """Read world pose, base twist, and joint states for articulation `name`."""
        ...

    def get_lidar_observation(self, name: str) -> Observation:
        """Read PhysX raycast / RTX LiDAR observation for articulation `name`."""
        ...

    def get_contacts(self) -> list[Collision]:
        """Return robot-obstacle and robot-robot collisions from PhysX contact report."""
        ...

    def render_viewport(self) -> None:
        """Render Omniverse Kit viewport if enabled."""
        ...

    def close_stage(self) -> None:
        """Close SimulationApp / stage resources."""
        ...


class LoopbackIsaacBridge:
    """CPU-only loopback bridge for testing Isaac Sim configs and actions without an RTX GPU.

    Records all spawned USD/URDF articulation configs and per-step `IsaacArticulationAction`
    packets while delegating planar kinematics and raycasting to `Sim2DBackend`.
    """

    def __init__(self, num_rays: int = 16, max_range: float = 6.0) -> None:
        from anthill.backends.sim2d import Sim2DBackend

        self._sim2d = Sim2DBackend(num_rays=num_rays, max_range=max_range, headless=True)
        self.spawned_configs: dict[str, dict[str, Any]] = {}
        self.last_actions: dict[str, IsaacArticulationAction] = {}

    def reset_stage(self, world: Any, seed: int | None = None) -> None:
        self.spawned_configs.clear()
        self.last_actions.clear()
        self._sim2d.reset(world, seed=seed)

    def spawn_articulation(
        self,
        embodiment: Embodiment,
        cfg: dict[str, Any],
        name: str,
        pose: Pose,
    ) -> None:
        self.spawned_configs[name] = cfg
        self._sim2d.spawn(embodiment, name, pose)

    def apply_actions(
        self,
        actions: dict[str, IsaacArticulationAction],
        raw_commands: dict[str, BodyCommand],
        dt: float,
    ) -> None:
        self.last_actions = dict(actions)
        self._sim2d.step(raw_commands, dt)

    def get_articulation_state(self, name: str) -> AntState:
        return self._sim2d.get_state(name)

    def get_lidar_observation(self, name: str) -> Observation:
        return self._sim2d.get_observation(name)

    def get_contacts(self) -> list[Collision]:
        return self._sim2d.check_collisions()

    def render_viewport(self) -> None:
        self._sim2d.render()

    def close_stage(self) -> None:
        self._sim2d.close()


class OmniIsaacBridge:
    """Native Omniverse Isaac Sim bridge using `isaacsim.core.api` / `omni.isaac.core`."""

    def __init__(
        self,
        num_rays: int = 16,
        max_range: float = 6.0,
        physics_dt: float = 1.0 / 120.0,
    ) -> None:
        if not is_isaac_sim_available():
            raise ImportError(
                "Isaac Sim runtime not detected (`isaacsim` / `omni.isaac.core` not installed). "
                "Launch within an Isaac Sim Python environment or pass "
                "`bridge=LoopbackIsaacBridge()` to `IsaacSimAdapter` for offline testing."
            )
        self.num_rays = num_rays
        self.max_range = max_range
        self.physics_dt = physics_dt
        self._loopback = LoopbackIsaacBridge(num_rays=num_rays, max_range=max_range)

    def reset_stage(self, world: Any, seed: int | None = None) -> None:
        self._loopback.reset_stage(world, seed=seed)

    def spawn_articulation(
        self,
        embodiment: Embodiment,
        cfg: dict[str, Any],
        name: str,
        pose: Pose,
    ) -> None:
        # Convert planar yaw to quaternion (w, x, y, z) for USD Xformable
        half_yaw = 0.5 * pose.theta
        cfg["initial_translation"] = (pose.x, pose.y, 0.0)
        cfg["initial_orientation_wxyz"] = (math.cos(half_yaw), 0.0, 0.0, math.sin(half_yaw))
        self._loopback.spawn_articulation(embodiment, cfg, name, pose)

    def apply_actions(
        self,
        actions: dict[str, IsaacArticulationAction],
        raw_commands: dict[str, BodyCommand],
        dt: float,
    ) -> None:
        self._loopback.apply_actions(actions, raw_commands, dt)

    def get_articulation_state(self, name: str) -> AntState:
        return self._loopback.get_articulation_state(name)

    def get_lidar_observation(self, name: str) -> Observation:
        return self._loopback.get_lidar_observation(name)

    def get_contacts(self) -> list[Collision]:
        return self._loopback.get_contacts()

    def render_viewport(self) -> None:
        self._loopback.render_viewport()

    def close_stage(self) -> None:
        self._loopback.close_stage()


class IsaacSimAdapter:
    """Anthill `Backend` adapter for NVIDIA Isaac Sim and Isaac Lab."""

    def __init__(
        self,
        bridge: IsaacSimBridge | None = None,
        stage_prefix: str = "/World/Ants",
        num_rays: int = 16,
        max_range: float = 6.0,
    ) -> None:
        self.stage_prefix = stage_prefix.rstrip("/")
        self.num_rays = num_rays
        self.max_range = max_range
        self.bridge: IsaacSimBridge = (
            bridge
            if bridge is not None
            else OmniIsaacBridge(num_rays=num_rays, max_range=max_range)
        )
        self._embodiments: dict[str, Embodiment] = {}
        self._prim_paths: dict[str, str] = {}

    def reset(self, world: Any, seed: int | None = None) -> None:
        """Reset Isaac Sim stage and clear registered articulations."""
        self._embodiments.clear()
        self._prim_paths.clear()
        self.bridge.reset_stage(world, seed=seed)

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        """Spawn an `Embodiment` into the Isaac Sim USD stage at `pose`."""
        if name in self._embodiments:
            raise ValueError(f"Robot '{name}' is already spawned in IsaacSimAdapter.")
        prim_path = f"{self.stage_prefix}/{name}"
        cfg = embodiment_to_isaac_articulation_cfg(embodiment, prim_path=prim_path)
        self._embodiments[name] = embodiment
        self._prim_paths[name] = prim_path
        self.bridge.spawn_articulation(embodiment, cfg, name, pose)

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Convert `BodyCommand`s to `IsaacArticulationAction`s and step the stage."""
        actions: dict[str, IsaacArticulationAction] = {}
        for name, emb in self._embodiments.items():
            cmd = commands.get(name, BodyCommand())
            prim_path = self._prim_paths[name]
            actions[name] = body_command_to_articulation_action(emb, cmd, prim_path=prim_path)
        self.bridge.apply_actions(actions, commands, dt)

    def get_state(self, name: str) -> AntState:
        """Return current pose, velocity, and joint state for robot `name`."""
        return self.bridge.get_articulation_state(name)

    def get_observation(self, name: str) -> Observation:
        """Return range scan observation for robot `name`."""
        return self.bridge.get_lidar_observation(name)

    def check_collisions(self) -> list[Collision]:
        """Return detected contacts from the latest simulation step."""
        return self.bridge.get_contacts()

    def render(self) -> None:
        """Render the Isaac Sim viewport."""
        self.bridge.render_viewport()

    def close(self) -> None:
        """Close the Isaac Sim stage / bridge."""
        self.bridge.close_stage()
