"""Prioritized space-time multi-robot path planner (Milestone 5)."""

from __future__ import annotations

from typing import Any

from anthill.core.types import Path


def plan(
    world: Any,
    starts: dict[str, tuple[float, float]],
    goals: dict[str, tuple[float, float]],
    footprint_radius: float = 0.15,
) -> dict[str, Path]:
    """Plan deconflicted space-time paths using prioritized planning."""
    raise NotImplementedError("TODO(Milestone 5): Implement prioritized space-time planner")
