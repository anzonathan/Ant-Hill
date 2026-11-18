"""Colony coordinator owning the backend, ants, trails, and slow/fast execution loops."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from anthill.core.ant import Ant
from anthill.core.embodiment import Embodiment
from anthill.core.metrics import ColonyMetrics
from anthill.core.task import Task, TaskStatus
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
        world: Any = None,
        planner: Any = None,
    ) -> None:
        if control_hz <= 0.0 or replan_hz <= 0.0:
            raise ValueError("control_hz and replan_hz must be positive.")
        self.backend = backend
        self.trails = trails
        self.control_hz = float(control_hz)
        self.replan_hz = float(replan_hz)
        self.world = world
        self.planner = planner
        self.ants: dict[str, Ant] = {}
        self._tasks: dict[str, Task] = {}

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
        """Run the slow (Queen replanning) and fast (50 Hz skill control) loops.

        The slow loop invokes `queen.plan` every `control_hz / replan_hz` steps. The
        fast loop advances active skills at `control_hz` Hz. Tasks are atomically
        claimed via `Trails` to prevent two ants from taking the same task.
        """
        dt = 1.0 / self.control_hz
        replan_every = max(1, int(round(self.control_hz / self.replan_hz)))
        self._tasks = {t.id: t for t in tasks}

        step = 0
        sim_time = 0.0
        total_collisions = 0
        idle_step_counts = 0
        planning_time = 0.0
        last_completion_time = 0.0
        n_ants = len(self.ants)

        while step < max_steps:
            step += 1
            sim_time += dt

            # Slow loop: replan assignments on a fixed cadence.
            if (step - 1) % replan_every == 0:
                t0 = time.perf_counter()
                assignments = queen.plan(self.snapshot(step, sim_time), tasks)
                planning_time += time.perf_counter() - t0
                self._apply_assignments(assignments)

            # Fast loop: advance active skills.
            commands: dict[str, Any] = {}
            idle_count = 0
            for ant in self.ants.values():
                skill = ant.active_skill
                if skill is None or skill.done():
                    idle_count += 1
                    continue
                commands[ant.name] = skill.step(ant, self.backend.get_observation(ant.name))
            idle_step_counts += idle_count

            self.backend.step(commands, dt)

            for ant in self.ants.values():
                prev = ant.state.pose
                ant.state = self.backend.get_state(ant.name)
                ant.distance_traveled += prev.distance_to(ant.state.pose)

            total_collisions += self._count_collisions(self.backend.check_collisions())

            for ant in self.ants.values():
                if ant.active_skill is not None and ant.active_skill.done():
                    if self._finalize(ant):
                        last_completion_time = sim_time

            if render or viewer:
                self.backend.render()

            if all(t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED) for t in tasks):
                break

        completed = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
        total = len(tasks)
        return ColonyMetrics(
            total_steps=step,
            sim_time=sim_time,
            tasks_total=total,
            tasks_completed=completed,
            success_rate=completed / total if total else 0.0,
            makespan=last_completion_time,
            total_path_length=sum(ant.distance_traveled for ant in self.ants.values()),
            collisions=total_collisions,
            idle_time_fraction=(idle_step_counts / (step * n_ants)) if step and n_ants else 0.0,
            planning_time_sec=planning_time,
        )

    def _make_skill(self, skill_name: str, target: Any) -> Any:
        from anthill.skills.navigate import NavigateSkill
        from anthill.skills.pick_place import PickPlaceSkill, PickSkill, PlaceSkill

        if skill_name == "navigate":
            return NavigateSkill(world=self.world, planner=self.planner)
        if skill_name == "pick":
            return PickSkill()
        if skill_name == "place":
            return PlaceSkill()
        if skill_name == "pick_place":
            return PickPlaceSkill(world=self.world, planner=self.planner)
        raise ValueError(f"Unknown skill '{skill_name}'.")

    def _apply_assignments(self, assignments: list[Any]) -> None:
        for assignment in assignments:
            ant = self.ants.get(assignment.ant_name)
            if ant is None or not ant.is_idle:
                continue
            task = self._tasks.get(assignment.task_id)
            if task is None or task.status == TaskStatus.COMPLETED:
                continue
            if ant.current_task_id == task.id:
                continue
            if not self.trails.claim_task(task.id, ant.name):
                continue

            task.status = TaskStatus.ASSIGNED
            task.assigned_to = ant.name
            skill = self._make_skill(assignment.skill_name, assignment.target)
            skill.start(ant, assignment.target)
            ant.active_skill = skill
            ant.current_task_id = task.id

    def _finalize(self, ant: Ant) -> bool:
        """Finalize a finished skill, updating task status and releasing claims."""
        task = self._tasks.get(ant.current_task_id) if ant.current_task_id else None
        succeeded = ant.active_skill is not None and ant.active_skill.success()
        if task is not None:
            if succeeded:
                task.status = TaskStatus.COMPLETED
                self.trails.complete_task(task.id)
            else:
                task.status = TaskStatus.FAILED
                self.trails.release_task(task.id, ant.name)
        ant.active_skill = None
        ant.current_task_id = None
        return succeeded

    @staticmethod
    def _count_collisions(collisions: list[Any]) -> int:
        """Count robot-obstacle collisions (static geometry contact = planning failure)."""
        return sum(1 for c in collisions if c.kind == "robot_obstacle")
