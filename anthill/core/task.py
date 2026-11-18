"""Task and orchestrator assignment primitives."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    """Lifecycle status of a swarm task."""

    PENDING = "pending"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskType(str, Enum):
    """Supported high-level swarm task categories."""

    NAVIGATE = "navigate"
    PICK_PLACE = "pick_place"
    CUSTOM = "custom"


@dataclass(slots=True)
class Task:
    """Unit of work allocated to an ant by the Queen."""

    id: str
    kind: TaskType = TaskType.NAVIGATE
    goal: tuple[float, float] = (0.0, 0.0)
    pick_pose: tuple[float, float] | None = None
    place_pose: tuple[float, float] | None = None
    instruction: str = ""
    priority: int = 0
    status: TaskStatus = TaskStatus.PENDING
    assigned_to: str | None = None


@dataclass(frozen=True, slots=True)
class Assignment:
    """Decision emitted by a Queen pairing an ant with a task and skill."""

    ant_name: str
    task_id: str
    skill_name: str = "navigate"
    target: Any = None
