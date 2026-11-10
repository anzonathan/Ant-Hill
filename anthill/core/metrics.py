"""Swarm evaluation and execution metrics."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ColonyMetrics:
    """Summary statistics collected over a Colony execution run."""

    total_steps: int = 0
    sim_time: float = 0.0
    tasks_total: int = 0
    tasks_completed: int = 0
    success_rate: float = 0.0
    makespan: float = 0.0
    total_path_length: float = 0.0
    collisions: int = 0
    idle_time_fraction: float = 0.0
    planning_time_sec: float = 0.0
