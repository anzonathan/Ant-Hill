"""Grid A* path planner with 8-connectivity and footprint inflation (Milestone 3)."""

from __future__ import annotations

from typing import Any

from anthill.core.types import Path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
) -> dict[str, Path]:
    """Plan independent 8-connected A* paths for each agent."""
    raise NotImplementedError("TODO(Milestone 3): Implement A* planner")
