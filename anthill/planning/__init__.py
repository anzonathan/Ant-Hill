"""Single- and multi-agent path planners for Anthill.

All planners share the common signature:
    `plan(world, starts, goals, ...) -> dict[str, Path]`
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from anthill.core.types import Path
from anthill.planning import aco, astar, cbs, prioritized, rrt_star


@runtime_checkable
class PlannerFn(Protocol):
    """Common functional interface implemented by all Anthill planners."""

    def __call__(
        self,
        world: Any,
        starts: dict[str, tuple[float, float]],
        goals: dict[str, tuple[float, float]],
    ) -> dict[str, Path]:
        """Compute a path per agent from `starts[name]` to `goals[name]`."""
        ...


__all__ = [
    "PlannerFn",
    "aco",
    "astar",
    "cbs",
    "prioritized",
    "rrt_star",
]
