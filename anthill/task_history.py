"""Per-task history for replay: status changes plus the assigned robot's trajectory.

The simulation loop records into a `TaskHistory`; the web server reads it from another
thread (`GET /api/tasks`, `GET /api/tasks/{id}`), so every access takes the lock.
"""

from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TaskEvent:
    status: str
    step: int
    t: float
    detail: str = ""


@dataclass
class TaskRecord:
    id: str
    robot: str
    kind: str  # "task" (initial run goal) or "command" (from chat)
    goal: tuple[float, float]
    path: list[tuple[float, float]]
    events: list[TaskEvent] = field(default_factory=list)
    # [t, x, y, theta] samples of the robot while the task is active.
    samples: list[tuple[float, float, float, float]] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.events[-1].status if self.events else "pending"

    @property
    def is_active(self) -> bool:
        return self.status == "in_progress"

    def summary(self) -> dict[str, Any]:
        start = self.events[0].t if self.events else 0.0
        end = self.events[-1].t if self.events and not self.is_active else None
        return {
            "id": self.id,
            "robot": self.robot,
            "kind": self.kind,
            "goal": list(self.goal),
            "status": self.status,
            "start_t": start,
            "end_t": end,
            "events": [vars(e) for e in self.events],
            "sample_count": len(self.samples),
        }

    def detail(self) -> dict[str, Any]:
        return {
            **self.summary(),
            "path": [list(p) for p in self.path],
            "samples": [list(s) for s in self.samples],
        }


class TaskHistory:
    """Thread-safe store of every task's events and trajectory."""

    def __init__(self, sample_every: int = 5, max_samples_per_task: int = 20000) -> None:
        self.sample_every = max(1, sample_every)
        self.max_samples = max_samples_per_task
        self._lock = threading.Lock()
        self._tasks: dict[str, TaskRecord] = {}

    def start(
        self,
        task_id: str,
        robot: str,
        kind: str,
        goal: tuple[float, float],
        path: list[tuple[float, float]],
        step: int,
        t: float,
        pose: tuple[float, float, float],
        detail: str = "",
    ) -> None:
        with self._lock:
            rec = TaskRecord(id=task_id, robot=robot, kind=kind, goal=goal, path=list(path))
            rec.events.append(TaskEvent("in_progress", step, t, detail))
            rec.samples.append((t, *pose))
            self._tasks[task_id] = rec

    def finish(
        self,
        task_id: str,
        status: str,
        step: int,
        t: float,
        pose: tuple[float, float, float] | None,
        detail: str = "",
    ) -> None:
        with self._lock:
            rec = self._tasks.get(task_id)
            if rec is None or not rec.is_active:
                return
            if pose is not None:
                rec.samples.append((t, *pose))
            rec.events.append(TaskEvent(status, step, t, detail))

    def sample(self, step: int, t: float, poses: dict[str, tuple[float, float, float]]) -> None:
        """Record the pose of every robot with an active task (every `sample_every` steps)."""
        if step % self.sample_every:
            return
        with self._lock:
            for rec in self._tasks.values():
                if rec.is_active and rec.robot in poses and len(rec.samples) < self.max_samples:
                    rec.samples.append((t, *poses[rec.robot]))

    def __deepcopy__(self, memo: dict[int, Any]) -> TaskHistory:
        # Mission keyframes deep-copy the whole session; locks cannot be copied.
        clone = TaskHistory(self.sample_every, self.max_samples)
        with self._lock:
            clone._tasks = copy.deepcopy(self._tasks, memo)
        return clone

    def summaries(self) -> list[dict[str, Any]]:
        with self._lock:
            return [rec.summary() for rec in self._tasks.values()]

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._tasks.get(task_id)
            return rec.detail() if rec is not None else None


__all__ = ["TaskEvent", "TaskHistory", "TaskRecord"]
