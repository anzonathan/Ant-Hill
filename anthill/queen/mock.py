"""Deterministic offline MockQueen orchestrator (Milestone 4)."""

from __future__ import annotations

from typing import Literal

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task

MockStrategy = Literal["nearest_free", "round_robin", "auction"]


class MockQueen:
    """Deterministic heuristic orchestrator requiring no API keys or network access."""

    def __init__(self, strategy: MockStrategy = "nearest_free") -> None:
        if strategy not in ("nearest_free", "round_robin", "auction"):
            raise ValueError(
                f"Unknown MockQueen strategy '{strategy}'. "
                "Expected 'nearest_free', 'round_robin', or 'auction'."
            )
        self.strategy: MockStrategy = strategy

    def plan(
        self,
        colony_snapshot: ColonySnapshot,
        tasks: list[Task],
    ) -> list[Assignment]:
        """Allocate tasks to idle ants using the configured deterministic strategy."""
        raise NotImplementedError("TODO(Milestone 4): Implement MockQueen.plan")
