"""Conflict-Based Search (CBS) optimal multi-agent path planner (Milestone 5)."""

from __future__ import annotations

from typing import Any

from anthill.core.types import Path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
    max_nodes: int = 500,
) -> dict[str, Path]:
    """Plan conflict-free multi-agent paths using CBS (capped for small instances)."""
    raise NotImplementedError("TODO(Milestone 5): Implement CBS planner")
