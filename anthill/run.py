"""Offline swarm demo runner powering the `anthill run` CLI command."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from anthill.backends.sim2d import CollisionMode, Sim2DBackend
from anthill.chat import get_llm_model, make_llm_chat_handler
from anthill.core.ant import Ant
from anthill.core.embodiment import Embodiment
from anthill.core.task import Task, TaskStatus
from anthill.core.types import AntState, BodyCommand, Pose
from anthill.embodiments import (
    make_diff_drive_robot,
    make_kiwi_robot,
    make_mecanum_robot,
    make_point_robot,
)
from anthill.llm_log import LLMCallLog, new_run_id
from anthill.planning.astar import plan as plan_astar
from anthill.server import SimHub
from anthill.skills.navigate import NavigateSkill
from anthill.viewer import WebViewer, build_view_state
from anthill.worlds.builder import add_random_obstacles, make_empty_world
from anthill.worlds.grid import GridWorld

EMBODIMENT_FACTORIES: dict[str, Callable[[], Embodiment]] = {
    "point": make_point_robot,
    "kiwi": make_kiwi_robot,
    "diff": make_diff_drive_robot,
    "mecanum": make_mecanum_robot,
}


@dataclass(slots=True)
class RunConfig:
    """Configuration for a `run_swarm` navigation demo."""

    backend: str = "sim2d"
    agents: int = 4
    width: float = 12.0
    height: float = 8.0
    resolution: float = 0.25
    embodiment: str = "point"
    random_obstacles: int = 0
    steps: int = 2000
    seed: int = 42
    goal_tol: float = 0.15
    collision_mode: CollisionMode = "slide"
    web: bool = False
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    open_browser: bool = True
    # With the web app on, keep serving after the run until Ctrl+C.
    web_hold: bool = True
    realtime: bool = False
    llm: bool = False
    draw: bool = False
    # JSONL log of every LLM call (prompt, chain of thought, tool calls, tokens, latency).
    # None with `llm=True` writes to logs/llm/<timestamp>_<run_id>.jsonl.
    llm_log: str | None = None
    run_id: str | None = None


def _sample_free_cells(
    world: GridWorld,
    n: int,
    footprint: float,
    rng: np.random.Generator,
) -> list[tuple[float, float]]:
    occ = world.to_occupancy_grid(inflation_radius=footprint)
    free = np.argwhere(~occ)
    if free.shape[0] < n * 2:
        raise ValueError(
            f"Not enough free cells for {n} starts + {n} goals; found {free.shape[0]}."
        )
    idx = rng.choice(free.shape[0], size=n * 2, replace=False)
    return [world.cell_to_world(int(r), int(c)) for r, c in free[idx]]


def run_swarm(cfg: RunConfig, world: GridWorld | None = None) -> dict:
    """Run an N-agent navigation demo and return a summary dict.

    Args:
        cfg: Run configuration.
        world: Optional prebuilt world (e.g. loaded from JSON).
            If None, an empty world of `cfg.width` x `cfg.height` is created.

    With `cfg.draw`, the web viewer opens in map-editor mode first (implies `cfg.web`);
    the run starts once the user presses "Start run" in the browser.
    """
    if cfg.backend != "sim2d":
        raise ValueError("`run_swarm` currently supports only the 'sim2d' backend.")

    world = world if world is not None else make_empty_world(cfg.width, cfg.height, cfg.resolution)
    if cfg.random_obstacles > 0:
        add_random_obstacles(world, n=cfg.random_obstacles, seed=cfg.seed)

    run_id = cfg.run_id or new_run_id()
    call_log: LLMCallLog | None = None
    if cfg.llm:
        call_log = (
            LLMCallLog(cfg.llm_log, run_id) if cfg.llm_log else LLMCallLog.for_run(run_id)
        )
        print(f"LLM call log: {call_log.path} (run {run_id})")

    viewer: WebViewer | None = None
    if cfg.web or cfg.draw:
        chat_handler = make_llm_chat_handler(seed=cfg.seed, log=call_log) if cfg.llm else None
        llm_model = get_llm_model() if cfg.llm else None
        viewer = WebViewer(
            host=cfg.web_host,
            port=cfg.web_port,
            open_browser=cfg.open_browser,
            chat_handler=chat_handler,
            llm_model=llm_model,
        ).start()
        print(f"Anthill live view: {viewer.url} (Ctrl+C to stop)")
        if cfg.draw:
            print("Map editor open in the browser: draw obstacles, then press Start run.")
            try:
                world = viewer.request_world(world)
            except KeyboardInterrupt:
                viewer.stop()
                raise

    backend = Sim2DBackend(collision_mode=cfg.collision_mode)
    backend.reset(world, seed=cfg.seed)
    rng = np.random.default_rng(cfg.seed)

    make_emb = EMBODIMENT_FACTORIES[cfg.embodiment]
    emb: Embodiment = make_emb()
    footprint = emb.footprint_radius

    free_pts = _sample_free_cells(world, cfg.agents, footprint, rng)
    starts = free_pts[: cfg.agents]
    goals = free_pts[cfg.agents :]

    ants: list[Ant] = []
    for i, (sx, sy) in enumerate(starts):
        name = f"ant_{i}"
        pose = Pose(x=sx, y=sy, theta=0.0)
        backend.spawn(emb, name, pose)
        ants.append(Ant(name=name, embodiment=emb, state=AntState(name=name, pose=pose)))

    start_map = {a.name: (a.state.pose.x, a.state.pose.y) for a in ants}
    goal_map = {a.name: goals[i] for i, a in enumerate(ants)}
    paths = plan_astar(world, start_map, goal_map, footprint)

    sim = _LiveSim(world, backend, ants, footprint, cfg.goal_tol, paths)
    for a, goal in zip(ants, goals, strict=True):
        sim.assign(a, goal, path=None, kind="task")
    initial_skills = {a.name: a.active_skill for a in ants}

    hub = viewer.hub if viewer is not None else None
    if viewer is not None:
        viewer.set_state(sim.view_state())
    if hub is not None:
        hub.accepting_commands = True

    def all_initial_done() -> bool:
        return all(s is not None and s.done() for s in initial_skills.values())

    try:
        while sim.steps < cfg.steps and not all_initial_done():
            sim.tick(hub, viewer, realtime=cfg.realtime)
        successes = sum(1 for s in initial_skills.values() if s is not None and s.success())
        steps_run = sim.steps

        if viewer is not None and cfg.web_hold:
            print(
                f"Run finished: {successes}/{cfg.agents} agents reached their goals. "
                f"Web app still running at {viewer.url}; chat commands still move "
                "robots (Ctrl+C to stop)."
            )
            try:
                while True:
                    sim.tick(hub, viewer, realtime=True)
            except KeyboardInterrupt:
                pass
    finally:
        if hub is not None:
            hub.stop_accepting()
        backend.close()
        if viewer is not None:
            viewer.set_state(sim.view_state())
            viewer.stop()

    return {
        "run_id": run_id,
        "llm_log": str(call_log.path) if call_log is not None else None,
        "agents": cfg.agents,
        "steps": steps_run,
        "successes": successes,
        "success_rate": successes / cfg.agents if cfg.agents else 0.0,
        "viewer_url": viewer.url if viewer is not None else None,
    }


class _LiveSim:
    """The stepping loop plus the chat commands that re-task robots while it runs."""

    DT = 1.0 / 50.0

    def __init__(
        self,
        world: GridWorld,
        backend: Sim2DBackend,
        ants: list[Ant],
        footprint: float,
        goal_tol: float,
        paths: dict[str, list[tuple[float, float]]],
    ) -> None:
        self.world = world
        self.backend = backend
        self.ants = {a.name: a for a in ants}
        self.order = [a.name for a in ants]
        self.footprint = footprint
        self.goal_tol = goal_tol
        self.paths = dict(paths)
        self.tasks: list[Task] = []
        self.ant_task: dict[str, Task] = {}
        self.steps = 0
        self.sim_time = 0.0
        self._occupancy = world.to_occupancy_grid(inflation_radius=footprint)
        self._loop_start = time.perf_counter()
        self._n_task = 0
        self._n_cmd = 0

    # -- task bookkeeping ---------------------------------------------------
    def assign(
        self,
        ant: Ant,
        goal: tuple[float, float],
        path: list[tuple[float, float]] | None,
        kind: str,
    ) -> Task:
        self._cancel(ant.name)
        skill = NavigateSkill(
            world=self.world,
            planner=plan_astar,
            footprint_radius=self.footprint,
            goal_tol=self.goal_tol,
        )
        skill.start(ant, path if path else goal)
        ant.active_skill = skill
        if kind == "task":
            task_id = f"task_{self._n_task}"
            self._n_task += 1
        else:
            self._n_cmd += 1
            task_id = f"cmd_{self._n_cmd}"
        task = Task(id=task_id, goal=goal, status=TaskStatus.IN_PROGRESS, assigned_to=ant.name)
        self.tasks.append(task)
        self.ant_task[ant.name] = task
        ant.current_task_id = task_id
        if path:
            self.paths[ant.name] = path
        return task

    def _cancel(self, name: str) -> None:
        task = self.ant_task.pop(name, None)
        if task is not None and task.status == TaskStatus.IN_PROGRESS:
            task.status = TaskStatus.FAILED
        ant = self.ants[name]
        ant.active_skill = None
        ant.current_task_id = None
        self.paths.pop(name, None)

    # -- chat commands --------------------------------------------------------
    def apply(self, name: str, args: dict) -> str:
        """Apply one chat tool call; returns a summary or raises ValueError."""
        return self.apply_detailed(name, args)["detail"]

    def apply_detailed(self, name: str, args: dict) -> dict:
        """Apply one chat tool call; returns detail, task_id, agent_ids or raises ValueError."""
        if name == "move_robot":
            return self._move(args)
        if name == "stop_robot":
            return self._stop(args)
        raise ValueError(f"unknown tool '{name}'")

    def _robot(self, value: object) -> Ant:
        robot = str(value or "").strip()
        if robot not in self.ants:
            raise ValueError(f"unknown robot '{robot}'. Robots: {', '.join(self.order)}")
        return self.ants[robot]

    def _move(self, args: dict) -> dict:
        ant = self._robot(args.get("robot"))
        try:
            x, y = float(args["x"]), float(args["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("x and y must be numbers") from exc
        w, h = self.world.width, self.world.height
        if not (0.0 <= x <= w and 0.0 <= y <= h):
            raise ValueError(f"target ({x:.2f}, {y:.2f}) is outside the {w:g} x {h:g} m world")
        row, col = self.world.world_to_cell(x, y)
        if self._occupancy[row, col]:
            raise ValueError(
                f"target ({x:.2f}, {y:.2f}) is inside or too close to an obstacle"
            )
        pose = ant.state.pose
        planned = plan_astar(
            self.world, {ant.name: (pose.x, pose.y)}, {ant.name: (x, y)}, self.footprint
        ).get(ant.name, [])
        if not planned:
            raise ValueError(f"no collision-free path from {ant.name} to ({x:.2f}, {y:.2f})")
        path = [(float(px), float(py)) for px, py in planned]
        if math.hypot(path[-1][0] - x, path[-1][1] - y) > 1e-6:
            path.append((x, y))
        task = self.assign(ant, (x, y), path=path, kind="command")
        length = sum(math.dist(a, b) for a, b in zip(path, path[1:], strict=False))
        return {
            "detail": (
                f"{ant.name} heading to ({x:.2f}, {y:.2f}) as {task.id}: "
                f"{length:.1f} m path, {len(path)} waypoints"
            ),
            "task_id": task.id,
            "agent_ids": [ant.name],
        }

    def _stop(self, args: dict) -> dict:
        target = str(args.get("robot") or "").strip()
        names = self.order if target.lower() == "all" else [self._robot(target).name]
        cancelled = [self.ant_task[n].id for n in names if n in self.ant_task]
        for name in names:
            self._cancel(name)
        return {
            "detail": f"stopped {', '.join(names)}",
            "task_id": ",".join(cancelled) or None,
            "agent_ids": names,
        }

    # -- stepping -------------------------------------------------------------
    def tick(self, hub: SimHub | None, viewer: WebViewer | None, realtime: bool) -> None:
        if hub is not None:
            for command in hub.drain_commands():
                try:
                    outcome = self.apply_detailed(command.name, command.args)
                    command.resolve(
                        True,
                        outcome["detail"],
                        task_id=outcome.get("task_id"),
                        agent_ids=outcome.get("agent_ids", []),
                    )
                except ValueError as exc:
                    command.resolve(False, str(exc))

        self.steps += 1
        self.sim_time += self.DT
        commands: dict[str, BodyCommand] = {}
        for name in self.order:
            ant = self.ants[name]
            skill = ant.active_skill
            if skill is not None and not skill.done():
                commands[name] = skill.step(ant, self.backend.get_observation(name))
            else:
                commands[name] = BodyCommand()
        self.backend.step(commands, self.DT)
        for name in self.order:
            ant = self.ants[name]
            ant.state = self.backend.get_state(name)
            skill = ant.active_skill
            task = self.ant_task.get(name)
            if skill is not None and skill.done() and task is not None:
                if task.status == TaskStatus.IN_PROGRESS:
                    task.status = TaskStatus.COMPLETED if skill.success() else TaskStatus.FAILED
                ant.current_task_id = None

        if viewer is not None:
            viewer.set_state(self.view_state())
        if realtime:
            elapsed = time.perf_counter() - self._loop_start
            if elapsed < self.DT:
                time.sleep(self.DT - elapsed)
            self._loop_start = time.perf_counter()

    def view_state(self) -> dict:
        return build_view_state(
            self.world,
            [self.ants[n] for n in self.order],
            self.tasks,
            self.paths,
            self.steps,
            self.sim_time,
        )
