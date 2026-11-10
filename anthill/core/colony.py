"""Colony coordinator owning the backend, ants, trails, and slow/fast execution loops."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from anthill.core.ant import Ant
from anthill.core.embodiment import Embodiment
from anthill.core.metrics import ColonyMetrics
from anthill.core.task import Task
from anthill.core.trails import Trails
from anthill.core.types import AntState, Pose

if TYPE_CHECKING:
    from anthill.backends.base import Backend
    from anthill.queen.base import Queen


@dataclass(frozen=True, slots=True)
class ColonySnapshot:
    """Read-only snapshot of colony state provided to `Queen.plan`."""

    step: int
    sim_time: float
    ant_states: dict[str, AntState]
    idle_ants: tuple[str, ...]
    active_assignments: dict[str, str]
    trails: Trails


class Colony:
    """Top-level swarm coordinator running the Queen slow loop and skill fast loop."""

    def __init__(
        self,
        backend: Backend,
        trails: Trails,
        control_hz: float = 50.0,
        replan_hz: float = 2.0,
    ) -> None:
        if control_hz <= 0.0 or replan_hz <= 0.0:
            raise ValueError("control_hz and replan_hz must be positive.")
        self.backend = backend
        self.trails = trails
        self.control_hz = float(control_hz)
        self.replan_hz = float(replan_hz)
        self.ants: dict[str, Ant] = {}

    def add_ant(self, embodiment: Embodiment, name: str, pose: Pose) -> Ant:
        """Spawn an ant in the backend and register it with the colony."""
        if name in self.ants:
            raise ValueError(f"Ant '{name}' already exists in colony.")
        self.backend.spawn(embodiment, name, pose)
        ant = Ant(name=name, embodiment=embodiment, state=AntState(name=name, pose=pose))
        self.ants[name] = ant
        return ant

    def snapshot(self, step: int = 0, sim_time: float = 0.0) -> ColonySnapshot:
        """Build a snapshot of current ant states and task assignments for the Queen."""
        states = {name: ant.state for name, ant in self.ants.items()}
        idle = tuple(name for name, ant in self.ants.items() if ant.is_idle)
        assignments = {
            name: ant.current_task_id
            for name, ant in self.ants.items()
            if ant.current_task_id is not None
        }
        return ColonySnapshot(
            step=step,
            sim_time=sim_time,
            ant_states=states,
            idle_ants=idle,
            active_assignments=assignments,
            trails=self.trails,
        )

    def run(
        self,
        queen: Queen,
        tasks: list[Task],
        max_steps: int = 1000,
        render: bool = False,
        viewer: bool = False,
    ) -> ColonyMetrics:
        """Run the slow (Queen replanning) and fast (50 Hz skill control) loops."""
        raise NotImplementedError("TODO(Milestone 4): Implement Colony slow/fast execution loop.")
