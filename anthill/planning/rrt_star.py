"""Continuous 2D RRT* path planner (Milestone 5)."""

from __future__ import annotations

from typing import Any

from anthill.core.types import Path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
    seed: int | None = None,
) -> dict[str, Path]:
    """Plan continuous collision-free paths using RRT*."""
    raise NotImplementedError("TODO(Milestone 5): Implement RRT* planner")
