"""Queen orchestrator Protocol definition."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task


@runtime_checkable
class Queen(Protocol):
    """High-level swarm orchestrator running in the slow planning loop."""

    def plan(
        self,
        colony_snapshot: ColonySnapshot,
        tasks: list[Task],
    ) -> list[Assignment]:
        """Compute task assignments for idle or active ants given a colony snapshot."""
        ...
