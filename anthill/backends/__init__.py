"""Simulation and hardware backends for Anthill."""

from __future__ import annotations

from anthill.backends.base import Backend
from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available
from anthill.backends.real import RealBackend
from anthill.backends.sim2d import Sim2DBackend


def make_backend(name: str = "sim2d") -> Backend:
    """Instantiate a backend by name ('sim2d', 'mujoco', or 'real')."""
    key = name.strip().lower()
    if key == "sim2d":
        return Sim2DBackend()
    if key == "mujoco":
        return MuJoCoBackend()
    if key == "real":
        return RealBackend()
    raise ValueError(f"Unknown backend '{name}'. Expected one of: 'sim2d', 'mujoco', 'real'.")


__all__ = [
    "Backend",
    "MuJoCoBackend",
    "RealBackend",
    "Sim2DBackend",
    "is_mujoco_available",
    "make_backend",
]
