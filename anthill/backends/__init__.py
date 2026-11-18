"""Simulation and hardware backends for Anthill."""

from __future__ import annotations

from anthill.adapters.isaac_sim import (
    IsaacSimAdapter,
    IsaacSimBridge,
    LoopbackIsaacBridge,
    is_isaac_sim_available,
)
from anthill.backends.base import Backend
from anthill.backends.mjcf import build_scene_xml, placeholder_robot_body
from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available
from anthill.backends.real import RealBackend
from anthill.backends.sim2d import Sim2DBackend


def make_backend(
    name: str = "sim2d",
    *,
    isaac_bridge: IsaacSimBridge | None = None,
) -> Backend:
    """Instantiate a backend by name ('sim2d', 'mujoco', 'isaac', or 'real')."""
    key = name.strip().lower()
    if key == "sim2d":
        return Sim2DBackend()
    if key == "mujoco":
        return MuJoCoBackend()
    if key in ("isaac", "isaac_sim", "isaacsim"):
        return IsaacSimAdapter(bridge=isaac_bridge)
    if key == "real":
        return RealBackend()
    raise ValueError(
        f"Unknown backend '{name}'. Expected one of: 'sim2d', 'mujoco', 'isaac', 'real'."
    )


__all__ = [
    "Backend",
    "build_scene_xml",
    "IsaacSimAdapter",
    "LoopbackIsaacBridge",
    "MuJoCoBackend",
    "placeholder_robot_body",
    "RealBackend",
    "Sim2DBackend",
    "is_isaac_sim_available",
    "is_mujoco_available",
    "make_backend",
]
