"""Deterministic offline MockQueen orchestrator."""

from __future__ import annotations

import math
from typing import Literal

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task, TaskStatus, TaskType

MockStrategy = Literal["nearest_free", "round_robin", "auction"]


class MockQueen:
    """Deterministic heuristic orchestrator requiring no API keys or network access.

    Strategies:
    - ``nearest_free``: each idle ant is greedily assigned its nearest unclaimed task.
    - ``round_robin``: idle ants pull tasks in a stable rotating order.
    - ``auction``: all (ant, task) pairs sorted by distance, greedily matched lowest first.
    """

    def __init__(self, strategy: MockStrategy = "nearest_free") -> None:
        if strategy not in ("nearest_free", "round_robin", "auction"):
            raise ValueError(
                f"Unknown MockQueen strategy '{strategy}'. "
                "Expected 'nearest_free', 'round_robin', or 'auction'."
            )
        self.strategy: MockStrategy = strategy
        self._rr_index = 0

    def plan(
        self,
        colony_snapshot: ColonySnapshot,
        tasks: list[Task],
    ) -> list[Assignment]:
        """Allocate unclaimed pending tasks to idle ants using the configured strategy."""
        idle = sorted(colony_snapshot.idle_ants)
        if not idle:
            return []
        available = [
            t
            for t in tasks
            if t.status == TaskStatus.PENDING
            and colony_snapshot.trails.get_claimant(t.id) is None
        ]
        if not available:
            return []

        if self.strategy == "nearest_free":
            return self._nearest_free(colony_snapshot, idle, available)
        if self.strategy == "round_robin":
            return self._round_robin(colony_snapshot, idle, available)
        return self._auction(colony_snapshot, idle, available)

    def _nearest_free(
        self,
        snapshot: ColonySnapshot,
        idle: list[str],
        available: list[Task],
    ) -> list[Assignment]:
        remaining = list(available)
        assignments: list[Assignment] = []
        for ant in idle:
            if not remaining:
                break
            pose = snapshot.ant_states[ant].pose
            task = min(
                remaining,
                key=lambda t: (pose.x - t.goal[0]) ** 2 + (pose.y - t.goal[1]) ** 2,
            )
            remaining.remove(task)
            assignments.append(self._assignment(ant, task))
        return assignments

    def _round_robin(
        self,
        snapshot: ColonySnapshot,
        idle: list[str],
        available: list[Task],
    ) -> list[Assignment]:
        remaining = list(available)
        assignments: list[Assignment] = []
        for ant in idle:
            if not remaining:
                break
            task = remaining[self._rr_index % len(remaining)]
            self._rr_index += 1
            remaining.remove(task)
            assignments.append(self._assignment(ant, task))
        return assignments

    def _auction(
        self,
        snapshot: ColonySnapshot,
        idle: list[str],
        available: list[Task],
    ) -> list[Assignment]:
        bids: list[tuple[float, str, Task]] = []
        for ant in idle:
            pose = snapshot.ant_states[ant].pose
            for task in available:
                d = math.hypot(pose.x - task.goal[0], pose.y - task.goal[1])
                bids.append((d, ant, task))
        bids.sort(key=lambda b: (b[0], b[1], b[2].id))

        assigned_ants: set[str] = set()
        assigned_tasks: set[str] = set()
        assignments: list[Assignment] = []
        for _, ant, task in bids:
            if ant in assigned_ants or task.id in assigned_tasks:
                continue
            assigned_ants.add(ant)
            assigned_tasks.add(task.id)
            assignments.append(self._assignment(ant, task))
        return assignments

    def _assignment(self, ant_name: str, task: Task) -> Assignment:
        if task.kind == TaskType.PICK_PLACE:
            return Assignment(
                ant_name=ant_name,
                task_id=task.id,
                skill_name="pick_place",
                target=(task.pick_pose or task.goal, task.place_pose or task.goal),
            )
        return Assignment(
            ant_name=ant_name,
            task_id=task.id,
            skill_name="navigate",
            target=task.goal,
        )
