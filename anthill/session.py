"""A live simulation session and the mission runner that drives it from the web app.

`LiveSim` is one session: the stepping loop plus the chat commands that re-task robots.
`build_session` creates step 0 of a session from a `SessionConfig` deterministically, so
the same config always produces the same starts, goals, and plans.

`MissionRunner` owns the current session in web mode. Each frame it handles mission
controls from the browser (pause, resume, speed, go to step, checkpoints, save, load,
new session), applies chat tool calls (recording them), replays recorded commands at
their steps, and pushes the state. See `anthill.mission` for the file format.
"""

from __future__ import annotations

import copy
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from anthill.backends.base import Backend
from anthill.backends.real import (
    DEFAULT_CALIBRATION_FILE,
    RealBackend,
    load_calibration_file,
    parse_address,
    real_embodiment,
    real_start_poses,
)
from anthill.backends.sim2d import Sim2DBackend
from anthill.control.teleop import Drive, PressTeleop
from anthill.core.ant import Ant
from anthill.core.task import Task, TaskStatus
from anthill.core.types import AntState, BodyCommand, Pose
from anthill.environments import DEFAULT_ENVIRONMENT_DIR, load_environment, save_environment
from anthill.mission import (
    Checkpoint,
    Mission,
    RecordedCommand,
    SessionConfig,
    load_mission,
    resolve_mission_file,
)
from anthill.planning.astar import _astar_grid
from anthill.planning.astar import plan as plan_astar
from anthill.robots import is_known, make_embodiment
from anthill.server import SimHub
from anthill.skills.navigate import NavigateSkill
from anthill.task_history import TaskHistory
from anthill.viewer import WebViewer, build_view_state
from anthill.worlds.builder import (
    add_random_obstacles,
    make_empty_world,
    world_from_dict,
    world_to_dict,
)
from anthill.worlds.grid import GridWorld

MAX_AGENTS = 32
MAX_RANDOM_OBSTACLES = 60
# Arena size limits for a new session (metres, and grid cells so planning stays fast).
MIN_ARENA_M = 0.5
MAX_ARENA_M = 100.0
MIN_RESOLUTION_M = 0.02
MAX_RESOLUTION_M = 1.0
MAX_ARENA_CELLS = 250_000


def parse_arena(args: dict, base: GridWorld) -> tuple[float, float, float]:
    """Width, height and grid resolution (m) from `args`, defaulting to `base`'s."""
    try:
        width = float(args.get("width", base.width))
        height = float(args.get("height", base.height))
        resolution = float(args.get("resolution", base.resolution))
    except (TypeError, ValueError) as exc:
        raise ValueError("width, height, and resolution must be numbers") from exc
    for label, value in (("width", width), ("height", height)):
        if not MIN_ARENA_M <= value <= MAX_ARENA_M:
            raise ValueError(f"{label} must be between {MIN_ARENA_M:g} and {MAX_ARENA_M:g} m")
    if not MIN_RESOLUTION_M <= resolution <= MAX_RESOLUTION_M:
        raise ValueError(
            f"grid resolution must be between {MIN_RESOLUTION_M:g} and {MAX_RESOLUTION_M:g} m"
        )
    cells = math.ceil(width / resolution) * math.ceil(height / resolution)
    if cells > MAX_ARENA_CELLS:
        raise ValueError(
            f"{width:g} x {height:g} m on a {resolution * 100:g} cm grid is {cells:,} cells; "
            f"use a coarser grid (at most {MAX_ARENA_CELLS:,} cells)"
        )
    return width, height, resolution


def parse_robot_addresses(value: object) -> list[str]:
    """Robot bridge addresses from the browser: a list (or comma/space-separated text)."""
    items = value.replace(",", " ").split() if isinstance(value, str) else value
    if not isinstance(items, list):
        raise ValueError("robots must be a list of addresses")
    robots: list[str] = []
    for item in items:
        spec = str(item).strip()
        if not spec:
            continue
        try:
            host, port = parse_address(spec)
        except ValueError as exc:
            raise ValueError(f"bad robot address '{spec}': {exc}") from exc
        key = f"{host}:{port}"
        if key in robots:
            raise ValueError(f"robot address {key} is listed twice")
        robots.append(key)
    if not robots:
        raise ValueError("add at least one robot address (e.g. 192.168.1.41)")
    if len(robots) > MAX_AGENTS:
        raise ValueError(f"at most {MAX_AGENTS} robots")
    return robots


def sample_free_cells(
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


BACKENDS = ("sim2d", "mujoco", "real")
MAX_MUJOCO_AGENTS = 8  # mesh-heavy robots; more makes each tick too slow on a laptop


def _make_backend(config: SessionConfig) -> Backend:
    if config.backend == "sim2d":
        return Sim2DBackend(collision_mode=config.collision_mode)  # type: ignore[arg-type]
    if config.backend == "mujoco":
        from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available

        if not is_mujoco_available():
            raise ValueError("the MuJoCo backend needs mujoco: uv sync --extra mujoco")
        # Headless: the window is a separate MuJoCoWindow, so keyframe copies stay cheap.
        return MuJoCoBackend(headless=True)
    if config.backend == "real":
        return RealBackend(robots=config.robots, calibration=config.calibration)
    raise ValueError(f"unknown backend '{config.backend}'. Choose from: {', '.join(BACKENDS)}")


def _build_real_session(config: SessionConfig) -> LiveSim:
    """Physical robots: no random starts or goals. Robots wait at known poses for commands."""
    if not config.robots:
        raise ValueError("the real backend needs at least one robot address (--robot HOST)")
    if len(config.robots) > MAX_AGENTS:
        raise ValueError(f"at most {MAX_AGENTS} robots")
    emb = real_embodiment(config.embodiment)
    world = world_from_dict(config.world)
    backend = _make_backend(config)
    backend.reset(world, seed=config.seed)
    occupancy = world.to_occupancy_grid(inflation_radius=emb.footprint_radius)
    ants: list[Ant] = []
    for i, pose in enumerate(
        real_start_poses(len(config.robots), emb.footprint_radius, world.resolution)
    ):
        r, c = world.world_to_cell(pose.x, pose.y)
        if pose.y >= world.height or occupancy[r, c]:
            raise ValueError(
                f"start ({pose.x:.1f}, {pose.y:.1f}) m for robot {i} is off the map or blocked; "
                "make the map taller or clear the left edge"
            )
        name = f"ant_{i}"
        backend.spawn(emb, name, pose)
        ants.append(Ant(name=name, embodiment=emb, state=AntState(name=name, pose=pose)))
    return LiveSim(world, backend, ants, emb.footprint_radius, config.goal_tol, {})


def build_session(config: SessionConfig) -> LiveSim:
    """Step 0 of a session: spawn robots at seeded starts and assign seeded goals."""
    if config.backend == "real":
        return _build_real_session(config)
    if not 1 <= config.agents <= MAX_AGENTS:
        raise ValueError(f"agents must be between 1 and {MAX_AGENTS}")
    if config.backend == "mujoco" and config.agents > MAX_MUJOCO_AGENTS:
        raise ValueError(f"MuJoCo sessions support at most {MAX_MUJOCO_AGENTS} robots")
    emb = make_embodiment(config.embodiment)  # raises ValueError for unknown models
    # Always build from the dict so a replay sees exactly the recorded world.
    world = world_from_dict(config.world)
    backend = _make_backend(config)
    backend.reset(world, seed=config.seed)
    rng = np.random.default_rng(config.seed)

    footprint = emb.footprint_radius
    free_pts = sample_free_cells(world, config.agents, footprint, rng)
    starts = free_pts[: config.agents]
    goals = free_pts[config.agents :]

    ants: list[Ant] = []
    for i, (sx, sy) in enumerate(starts):
        name = f"ant_{i}"
        pose = Pose(x=sx, y=sy, theta=0.0)
        backend.spawn(emb, name, pose)
        ants.append(Ant(name=name, embodiment=emb, state=AntState(name=name, pose=pose)))

    start_map = {a.name: (a.state.pose.x, a.state.pose.y) for a in ants}
    goal_map = {a.name: goals[i] for i, a in enumerate(ants)}
    paths = plan_astar(world, start_map, goal_map, footprint)

    sim = LiveSim(world, backend, ants, footprint, config.goal_tol, paths)
    for a, goal in zip(ants, goals, strict=True):
        sim.assign(a, goal, path=None, kind="task")
    return sim


class LiveSim:
    """The stepping loop plus the chat commands that re-task robots while it runs."""

    DT = 1.0 / 50.0

    def __init__(
        self,
        world: GridWorld,
        backend: Backend,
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
        self.history = TaskHistory()
        self._occupancy = world.to_occupancy_grid(inflation_radius=footprint)
        self._loop_start = time.perf_counter()
        self._n_task = 0
        self._n_cmd = 0
        # name -> (step, x, y) of the last time the ant made progress; see _unstick.
        self._progress: dict[str, tuple[int, float, float]] = {}
        # Robots under keyboard control, with their current drive (see anthill.control).
        self.teleop: dict[str, Drive] = {}

    # -- task bookkeeping ---------------------------------------------------
    def assign(
        self,
        ant: Ant,
        goal: tuple[float, float],
        path: list[tuple[float, float]] | None,
        kind: str,
    ) -> Task:
        self._n_cmd += kind != "task"
        task_id = f"task_{self._n_task}" if kind == "task" else f"cmd_{self._n_cmd}"
        self._n_task += kind == "task"
        self._cancel(ant.name, f"replaced by {task_id}")
        skill = NavigateSkill(
            world=self.world,
            planner=plan_astar,
            footprint_radius=self.footprint,
            goal_tol=self.goal_tol,
        )
        skill.start(ant, path if path else goal)
        ant.active_skill = skill
        task = Task(id=task_id, goal=goal, status=TaskStatus.IN_PROGRESS, assigned_to=ant.name)
        self.tasks.append(task)
        self.ant_task[ant.name] = task
        ant.current_task_id = task_id
        if path:
            self.paths[ant.name] = path
        pose = ant.state.pose
        self.history.start(
            task_id,
            ant.name,
            kind,
            goal,
            self.paths.get(ant.name, []),
            self.steps,
            self.sim_time,
            (pose.x, pose.y, pose.theta),
            detail="from chat" if kind == "command" else "initial goal",
        )
        return task

    def _pose(self, name: str) -> tuple[float, float, float]:
        pose = self.ants[name].state.pose
        return (pose.x, pose.y, pose.theta)

    def _cancel(self, name: str, reason: str = "cancelled") -> None:
        task = self.ant_task.pop(name, None)
        if task is not None and task.status == TaskStatus.IN_PROGRESS:
            task.status = TaskStatus.FAILED
            self.history.finish(
                task.id, "cancelled", self.steps, self.sim_time, self._pose(name), reason
            )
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
        if name == "drive_robot":  # keyboard teleop; not an LLM tool
            return self._drive(args)
        raise ValueError(f"unknown tool '{name}'")

    def _drive(self, args: dict) -> dict:
        """Keyboard teleop: hold a drive command (fractions of top speed) until changed.

        A non-zero drive cancels the robot's task, so the keyboard always wins. A zero
        drive hands the robot back: it stands still until the next command.
        """
        ant = self._robot(args.get("robot"))
        try:
            drive = Drive.clipped(
                float(args.get("forward", 0.0)),
                float(args.get("left", 0.0)),
                float(args.get("turn", 0.0)),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("forward, left and turn must be numbers") from exc
        if drive.is_stop:
            self.teleop.pop(ant.name, None)
            return {
                "detail": f"{ant.name} released by keyboard",
                "task_id": None,
                "agent_ids": [ant.name],
            }
        if ant.name in self.ant_task or ant.active_skill is not None:
            self._cancel(ant.name, "taken over by keyboard")
        self.teleop[ant.name] = drive
        return {
            "detail": f"{ant.name} under keyboard control",
            "task_id": None,
            "agent_ids": [ant.name],
        }

    def _robot(self, value: object) -> Ant:
        robot = str(value or "").strip()
        if robot not in self.ants:
            raise ValueError(f"unknown robot '{robot}'. Robots: {', '.join(self.order)}")
        return self.ants[robot]

    # A target this close to a valid spot is corrected instead of rejected: "go to the
    # corner" names (0, 0), which no robot body can reach, and small models rarely
    # recover from a rejection. Farther targets (typos, wrong units) are still rejected.
    SNAP_DISTANCE = 1.0

    def _nearest_free(self, x: float, y: float) -> tuple[float, float] | None:
        rows, cols = np.nonzero(~self._occupancy)
        if rows.size == 0:
            return None
        res = self.world.resolution
        xs, ys = (cols + 0.5) * res, (rows + 0.5) * res
        i = int(np.argmin((xs - x) ** 2 + (ys - y) ** 2))
        return float(xs[i]), float(ys[i])

    def _reachable_target(self, x: float, y: float) -> tuple[float, float, str]:
        """Return a reachable (x, y) and a note on why it differs, or raise ValueError."""
        w, h = self.world.width, self.world.height
        inside = 0.0 <= x <= w and 0.0 <= y <= h
        if inside and not self._occupancy[self.world.world_to_cell(x, y)]:
            return x, y, ""
        problem = (
            "is inside or too close to an obstacle or wall"
            if inside
            else f"is outside the {w:g} x {h:g} m world"
        )
        nearest = self._nearest_free(x, y)
        if nearest is not None and math.dist((x, y), nearest) <= self.SNAP_DISTANCE:
            return nearest[0], nearest[1], f"({x:.2f}, {y:.2f}) {problem}"
        raise ValueError(f"target ({x:.2f}, {y:.2f}) {problem}" + self._nearest_free_hint(x, y))

    def _nearest_free_hint(self, x: float, y: float) -> str:
        """'; nearest free point is (x, y)' for a rejected target, so the model can retry."""
        nearest = self._nearest_free(x, y)
        if nearest is None:
            return ""
        return f"; nearest free point is ({nearest[0]:.2f}, {nearest[1]:.2f})"

    def _taken_points(self, name: str) -> list[tuple[float, float]]:
        """Goals of other robots' active tasks, and where idle robots are parked."""
        points = []
        for other, other_ant in self.ants.items():
            if other == name:
                continue
            task = self.ant_task.get(other)
            if task is not None:
                points.append((float(task.goal[0]), float(task.goal[1])))
            else:
                points.append(other_ant.state.pose.position())
        return points

    def _spread_target(self, name: str, x: float, y: float) -> tuple[float, float]:
        """Move a target off a spot another robot already holds, to the nearest free one.

        Small models often send every robot to the same point ("all go to the center");
        without this they all aim for one cell and jam.
        """
        spacing = 2.0 * self.footprint + 0.1
        taken = self._taken_points(name)
        if all(math.dist((x, y), p) >= spacing for p in taken):
            return x, y
        rows, cols = np.nonzero(~self._occupancy)
        res = self.world.resolution
        xs, ys = (cols + 0.5) * res, (rows + 0.5) * res
        ok = np.ones(xs.shape, dtype=bool)
        for px, py in taken:
            ok &= (xs - px) ** 2 + (ys - py) ** 2 >= spacing**2
        if not ok.any():
            return x, y
        d2 = np.where(ok, (xs - x) ** 2 + (ys - y) ** 2, np.inf)
        i = int(np.argmin(d2))
        return float(xs[i]), float(ys[i])

    def _move(self, args: dict) -> dict:
        ant = self._robot(args.get("robot"))
        self.teleop.pop(ant.name, None)  # a chat command takes the robot back
        try:
            x, y = float(args["x"]), float(args["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("x and y must be numbers") from exc
        requested = (x, y)
        x, y, snap_note = self._reachable_target(x, y)
        x, y = self._spread_target(ant.name, x, y)
        pose = ant.state.pose
        # Route around the other robots where possible; the plain plan ignores them and
        # can send the ant straight into a parked robot.
        planned = self._plan_around_robots(ant.name, (x, y)) or plan_astar(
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
                + _adjust_note(requested, (x, y), snap_note)
            ),
            "task_id": task.id,
            "agent_ids": [ant.name],
        }

    def _stop(self, args: dict) -> dict:
        target = str(args.get("robot") or "").strip()
        names = self.order if target.lower() == "all" else [self._robot(target).name]
        cancelled = [self.ant_task[n].id for n in names if n in self.ant_task]
        for name in names:
            self._cancel(name, "stopped by stop_robot")
            self.teleop.pop(name, None)
        return {
            "detail": f"stopped {', '.join(names)}",
            "task_id": ",".join(cancelled) or None,
            "agent_ids": names,
        }

    # -- robot-aware replanning ------------------------------------------------
    STALL_STEPS = 50  # 1 s without progress counts as stuck
    STALL_DIST = 0.05  # metres an ant must move to count as progress

    def _plan_around_robots(
        self, name: str, goal: tuple[float, float]
    ) -> list[tuple[float, float]]:
        """A* path for `name` to `goal` treating the other robots as obstacles.

        Returns [] when the goal is covered by another robot or no such path exists.
        """
        occ = self._occupancy.copy()
        res = self.world.resolution
        xs = (np.arange(occ.shape[1]) + 0.5) * res
        ys = (np.arange(occ.shape[0]) + 0.5) * res
        gx, gy = np.meshgrid(xs, ys)
        for other in self.order:
            if other == name:
                continue
            p = self.ants[other].state.pose
            r_eff = self.ants[other].embodiment.footprint_radius + self.footprint
            occ |= (gx - p.x) ** 2 + (gy - p.y) ** 2 <= r_eff**2
        pose = self.ants[name].state.pose
        start = self.world.world_to_cell(pose.x, pose.y)
        end = self.world.world_to_cell(*goal)
        if occ[end]:
            return []
        occ[start] = False  # touching robots may inflate over the ant's own cell
        cells = _astar_grid(occ, start, end)
        if not cells:
            return []
        path = [self.world.cell_to_world(r, c) for r, c in cells]
        if math.hypot(path[-1][0] - goal[0], path[-1][1] - goal[1]) > 1e-6:
            path.append((float(goal[0]), float(goal[1])))
        return path

    def _unstick(self, name: str) -> None:
        """Replan around other robots when an ant has made no progress for a while.

        The planner ignores robots, so two ants on crossing paths can push against
        each other until they time out. A stalled ant gets a detour around the
        robots' current positions instead.
        """
        ant = self.ants[name]
        skill = ant.active_skill
        pose = ant.state.pose
        ref = self._progress.get(name)
        if skill is None or skill.done():
            self._progress.pop(name, None)
            return
        if ref is None or math.hypot(pose.x - ref[1], pose.y - ref[2]) > self.STALL_DIST:
            self._progress[name] = (self.steps, pose.x, pose.y)
            return
        if self.steps - ref[0] < self.STALL_STEPS:
            return
        self._progress[name] = (self.steps, pose.x, pose.y)
        task = self.ant_task.get(name)
        if task is None or not isinstance(skill, NavigateSkill):
            return
        path = self._plan_around_robots(name, task.goal)
        if path:
            skill.replan(path)
            self.paths[name] = path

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
            drive = self.teleop.get(name)
            if drive is not None:
                commands[name] = drive.to_command(ant.embodiment)
            elif skill is not None and not skill.done():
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
                    ok = skill.success()
                    task.status = TaskStatus.COMPLETED if ok else TaskStatus.FAILED
                    self.history.finish(
                        task.id,
                        task.status.value,
                        self.steps,
                        self.sim_time,
                        self._pose(name),
                        "reached goal" if ok else "gave up (timed out or blocked)",
                    )
                ant.current_task_id = None
            self._unstick(name)
        self.history.sample(
            self.steps, self.sim_time, {name: self._pose(name) for name in self.order}
        )

        if viewer is not None:
            viewer.set_state(self.view_state())
        if realtime:
            elapsed = time.perf_counter() - self._loop_start
            if elapsed < self.DT:
                time.sleep(self.DT - elapsed)
            self._loop_start = time.perf_counter()

    def view_state(self) -> dict:
        state = build_view_state(
            self.world,
            [self.ants[n] for n in self.order],
            self.tasks,
            self.paths,
            self.steps,
            self.sim_time,
        )
        state["teleop"] = [n for n in self.order if n in self.teleop]
        return state


class MissionRunner:
    """Drives the web app's current session and records it as a mission.

    Recording model: `mission.commands` is the command timeline of the current session.
    `cursor` is the index of the next recorded command not yet applied. When the session
    is behind the end of the recording (after "go to step" or loading a mission),
    running replays the recorded commands at their steps. A new chat command issued
    there branches the recording: later commands and checkpoints are dropped.

    Jumping to a step re-simulates from the nearest keyframe: a deep copy of the
    session taken every `keyframe_every` steps (about 4 ms each), so a jump never
    replays more than a few hundred steps.
    """

    SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
    KEYFRAME_EVERY = 250
    MAX_KEYFRAMES = 240

    def __init__(
        self,
        hub: SimHub,
        mission_dir: str | Path,
        run_id: str | None = None,
        show_mujoco_window: bool = True,
        environment_dir: str | Path = DEFAULT_ENVIRONMENT_DIR,
        calibration_file: str | Path = DEFAULT_CALIBRATION_FILE,
    ) -> None:
        self.hub = hub
        # Real robots started from the browser read their calibration from here.
        self.calibration_file = Path(calibration_file)
        hub.calibration_file = self.calibration_file
        self.environment_dir = Path(environment_dir)
        hub.environment_dir = self.environment_dir
        # MuJoCo sessions also open a native 3D window (see anthill.backends.mujoco_window).
        self.show_mujoco_window = show_mujoco_window
        self.window: Any = None
        self._press: PressTeleop | None = None
        self._window_notice_shown = False
        self.mission_dir = Path(mission_dir)
        self.run_id = run_id
        self.sim: LiveSim | None = None
        self.mission: Mission | None = None
        self.cursor = 0
        self.paused = False
        self.speed = 1.0
        self.session_id = 0
        self.saved_file: str | None = None
        self.is_dirty = False
        self.notice: str | None = None
        # Options for the new session waiting on the browser map editor.
        self._pending_new: dict[str, Any] | None = None
        self._frame_start = time.perf_counter()
        # step -> (deep copy of the session at that step, cursor at that step)
        self._keyframes: dict[int, tuple[LiveSim, int]] = {}
        self._keyframe_every = self.KEYFRAME_EVERY
        hub.mission_dir = self.mission_dir
        hub.controls_enabled = True

    # -- session lifecycle ----------------------------------------------------
    def start(
        self,
        config: SessionConfig,
        name: str | None = None,
        mission: Mission | None = None,
        saved_file: str | None = None,
        paused: bool = False,
    ) -> None:
        """Replace the current session with step 0 of `config` (or of `mission`)."""
        sim = build_session(mission.config if mission is not None else config)
        previous = self.sim
        if previous is not None and isinstance(previous.backend, RealBackend):
            previous.backend.close()  # stop the old robots and release the UDP socket
        self.session_id += 1
        self.sim = sim
        self.mission = mission or Mission(
            name=name or f"Mission {self.session_id}",
            config=config,
            run_id=self.run_id,
        )
        self.cursor = 0
        self._keyframes = {}
        self._keyframe_every = self.KEYFRAME_EVERY
        self.paused = paused
        self.saved_file = saved_file
        self.is_dirty = mission is None
        self.notice = None
        self.hub.task_history = sim.history
        self.hub.accepting_commands = True
        self.push()

    def load_file(self, path: str | Path, paused: bool = False) -> None:
        mission = load_mission(path)
        _refuse_real_replay(mission)
        self.start(mission.config, mission=mission, saved_file=Path(path).name, paused=paused)

    @property
    def is_editing(self) -> bool:
        return self._pending_new is not None

    @property
    def on_hardware(self) -> bool:
        """True when the session drives physical robots (no rewinding them)."""
        return self.mission is not None and self.mission.config.backend == "real"

    def _refuse_on_hardware(self, what: str) -> None:
        if self.on_hardware:
            raise ValueError(
                f"cannot {what} while driving real robots; restart `anthill run` instead"
            )

    @property
    def is_replaying(self) -> bool:
        if self.sim is None or self.mission is None:
            return False
        return self.cursor < len(self.mission.commands) or self.sim.steps < self.mission.end_step

    # -- one frame ----------------------------------------------------------------
    def run_frame(self, realtime: bool = True) -> None:
        """Handle controls and chat commands, advance the sim, push state, then pace."""
        self._handle_controls()
        if self.is_editing:
            world = self.hub.take_world()
            if world is not None:
                self._finish_new_session(world)
            self._pace(LiveSim.DT)
            return
        for robot in self.hub.stale_teleop():
            # The browser stopped sending (tab hidden, connection lost): stop the robot.
            self.hub.enqueue("drive_robot", {"robot": robot, **Drive().as_args()})
        self._handle_tool_commands()
        if self.paused or self.sim is None:
            self.push()
            self._pace(LiveSim.DT)
            return
        ticks = max(1, int(self.speed))
        for _ in range(ticks):
            self._advance()
        self.push()
        if realtime:
            self._pace(ticks * LiveSim.DT / self.speed)
        else:
            self._frame_start = time.perf_counter()

    def _pace(self, period: float) -> None:
        elapsed = time.perf_counter() - self._frame_start
        if elapsed < period:
            time.sleep(period - elapsed)
        self._frame_start = time.perf_counter()

    def _apply_due(self, sim: LiveSim) -> None:
        """Apply the recorded commands scheduled for `sim.steps`."""
        assert self.mission is not None
        commands = self.mission.commands
        while self.cursor < len(commands) and commands[self.cursor].step <= sim.steps:
            recorded = commands[self.cursor]
            self.cursor += 1
            try:
                sim.apply_detailed(recorded.name, recorded.args)
            except ValueError as exc:  # recorded commands succeeded once; flag drift
                self.notice = f"Replay of {recorded.name} at step {recorded.step} failed: {exc}"

    def _step(self, sim: LiveSim) -> None:
        """Apply due recorded commands, tick once, and keep a keyframe when one is due."""
        self._apply_due(sim)
        sim.tick(None, None, realtime=False)
        if sim.steps % self._keyframe_every == 0 and sim.steps not in self._keyframes:
            self._keyframes[sim.steps] = (copy.deepcopy(sim), self.cursor)
            if len(self._keyframes) > self.MAX_KEYFRAMES:
                self._keyframe_every *= 2
                self._keyframes = {
                    k: v for k, v in self._keyframes.items() if k % self._keyframe_every == 0
                }

    def _advance(self) -> None:
        assert self.sim is not None and self.mission is not None
        self._step(self.sim)
        if self.sim.steps > self.mission.end_step:
            self.mission.end_step = self.sim.steps

    def push(self) -> None:
        if self.sim is None or self.is_editing:
            return
        self._sync_window()
        state = {**self.sim.view_state(), "session": self.session_view()}
        if isinstance(self.sim.backend, RealBackend):
            state["links"] = self.sim.backend.status()
        self.hub.set_state(state)

    # -- MuJoCo 3D window -------------------------------------------------------
    def _sync_window(self) -> None:
        assert self.sim is not None and self.mission is not None
        if self.mission.config.backend != "mujoco" or not self.show_mujoco_window:
            self.close_window()
            return
        if self.window is None:
            from anthill.backends.mujoco_window import MuJoCoWindow

            self.window = MuJoCoWindow(on_key=self._on_window_key)
        if self._press is None or self._press.robots != self.sim.order:
            self._press = PressTeleop(list(self.sim.order))
        self.window.show(self.sim.backend, key=self.session_id)
        if self.window.error and not self._window_notice_shown:
            self._window_notice_shown = True
            self.notice = self.window.error

    def _on_window_key(self, keycode: int) -> None:
        """A key pressed in the MuJoCo window (viewer thread): drive via the sim queue."""
        press = self._press
        if press is None:
            return
        before = press.robot
        press.on_key(keycode)
        if press.robot != before:  # Tab / 1-9 picked another robot: release the old one
            self.hub.enqueue("drive_robot", {"robot": before, **Drive().as_args()})
        self.hub.enqueue("drive_robot", {"robot": press.robot, **press.drive.as_args()})

    def close_window(self) -> None:
        if self.window is not None:
            self.window.close()
        self.window = None
        self._press = None

    def session_view(self) -> dict[str, Any]:
        assert self.sim is not None and self.mission is not None
        mission = self.mission
        return {
            "id": self.session_id,
            "name": mission.name,
            "status": "editing" if self.is_editing else "paused" if self.paused else "running",
            "is_replaying": self.is_replaying,
            "step": self.sim.steps,
            "sim_time": self.sim.sim_time,
            "end_step": max(mission.end_step, self.sim.steps),
            "dt": LiveSim.DT,
            "speed": self.speed,
            "checkpoints": [vars(c) for c in mission.checkpoints],
            "commands": [
                {**vars(c), "is_applied": i < self.cursor} for i, c in enumerate(mission.commands)
            ],
            "saved_file": self.saved_file,
            "is_dirty": self.is_dirty,
            "notice": self.notice,
            "config": {
                "agents": mission.config.agents,
                "embodiment": mission.config.embodiment,
                "backend": mission.config.backend,
                "seed": mission.config.seed,
                "robots": list(mission.config.robots),
                "world": {
                    "width": self.sim.world.width,
                    "height": self.sim.world.height,
                    "resolution": self.sim.world.resolution,
                },
            },
        }

    # -- recording --------------------------------------------------------------
    def _branch(self) -> str | None:
        """Drop the recording after the current step (a new command changes the future)."""
        assert self.sim is not None and self.mission is not None
        mission, step = self.mission, self.sim.steps
        if not self.is_replaying:
            return None
        dropped = len(mission.commands) - self.cursor
        kept = [c for c in mission.checkpoints if c.step <= step]
        dropped_cp = len(mission.checkpoints) - len(kept)
        mission.commands = mission.commands[: self.cursor]
        mission.checkpoints = kept
        mission.end_step = step
        # Keyframes at `step` hold the state before this step's commands: still valid.
        self._keyframes = {k: v for k, v in self._keyframes.items() if k <= step}
        self.is_dirty = True
        self.notice = (
            f"Recording branched at step {step}: dropped {dropped} later command(s) "
            f"and {dropped_cp} later checkpoint(s)."
        )
        return self.notice

    def _handle_tool_commands(self) -> None:
        for command in self.hub.drain_commands():
            if self.sim is None or self.mission is None:
                command.resolve(False, "No session is running.")
                continue
            try:
                outcome = self.sim.apply_detailed(command.name, command.args)
            except ValueError as exc:
                command.resolve(False, str(exc))
                continue
            branched = self._branch()
            self.mission.commands.insert(
                self.cursor,
                RecordedCommand(step=self.sim.steps, name=command.name, args=dict(command.args)),
            )
            self.cursor += 1
            self.is_dirty = True
            detail = outcome["detail"] + (f" ({branched})" if branched else "")
            command.resolve(
                True,
                detail,
                task_id=outcome.get("task_id"),
                agent_ids=outcome.get("agent_ids", []),
            )

    # -- mission controls --------------------------------------------------------
    def _handle_controls(self) -> None:
        for control in self.hub.drain_controls():
            handler = getattr(self, f"_control_{control.name}", None)
            if handler is None:
                control.resolve(False, f"unknown mission action '{control.name}'")
                continue
            if self.is_editing and control.name not in ("cancel_edit", "new_session"):
                control.resolve(False, "Finish or cancel the map editor first.")
                continue
            if self.sim is None and control.name not in ("new_session", "load"):
                control.resolve(False, "No session is running.")
                continue
            try:
                detail, meta = handler(control.args)
            except ValueError as exc:
                control.resolve(False, str(exc))
                continue
            control.resolve(True, detail, **meta)
            self.push()

    def _control_pause(self, args: dict) -> tuple[str, dict]:
        self.paused = True
        return f"paused at step {self.sim.steps}", {}  # type: ignore[union-attr]

    def _control_resume(self, args: dict) -> tuple[str, dict]:
        self.paused = False
        return "running", {}

    def _control_speed(self, args: dict) -> tuple[str, dict]:
        try:
            speed = float(args.get("speed", 1.0))
        except (TypeError, ValueError) as exc:
            raise ValueError("speed must be a number") from exc
        if speed not in self.SPEEDS:
            raise ValueError(f"speed must be one of {', '.join(f'{s:g}' for s in self.SPEEDS)}")
        self.speed = speed
        return f"speed {speed:g}x", {}

    def _control_goto(self, args: dict) -> tuple[str, dict]:
        self._refuse_on_hardware("rewind or re-simulate")
        assert self.sim is not None and self.mission is not None
        try:
            target = int(args.get("step", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("step must be an integer") from exc
        end = max(self.mission.end_step, self.sim.steps)
        target = max(0, min(target, end))
        t0 = time.perf_counter()
        sim = self.sim
        start_step = sim.steps if sim.steps <= target else -1
        best = max((k for k in self._keyframes if k <= target), default=-1)
        if best > start_step:
            snapshot, cursor = self._keyframes[best]
            sim, self.cursor = copy.deepcopy(snapshot), cursor
        elif start_step < 0:
            sim = build_session(self.mission.config)
            self.cursor = 0
        while sim.steps < target:
            self._step(sim)
        self.sim = sim
        self.hub.task_history = sim.history
        self.paused = True
        took = time.perf_counter() - t0
        return f"at step {target} (re-simulated in {took:.2f} s)", {"step": target}

    def _control_checkpoint(self, args: dict) -> tuple[str, dict]:
        assert self.sim is not None and self.mission is not None
        step = self.sim.steps
        label = str(args.get("label") or "").strip() or f"Step {step}"
        next_id = max((c.id for c in self.mission.checkpoints), default=0) + 1
        checkpoint = Checkpoint(id=next_id, step=step, sim_time=self.sim.sim_time, label=label)
        self.mission.checkpoints.append(checkpoint)
        self.mission.checkpoints.sort(key=lambda c: (c.step, c.id))
        self.is_dirty = True
        return f"checkpoint '{label}' at step {step}", {"checkpoint": vars(checkpoint)}

    def _control_delete_checkpoint(self, args: dict) -> tuple[str, dict]:
        assert self.mission is not None
        before = len(self.mission.checkpoints)
        self.mission.checkpoints = [c for c in self.mission.checkpoints if c.id != args.get("id")]
        if len(self.mission.checkpoints) == before:
            raise ValueError(f"no checkpoint with id {args.get('id')!r}")
        self.is_dirty = True
        return "checkpoint deleted", {}

    def _control_rename(self, args: dict) -> tuple[str, dict]:
        assert self.mission is not None
        name = str(args.get("name") or "").strip()
        if not name:
            raise ValueError("name must not be empty")
        self.mission.name = name[:80]
        self.is_dirty = True
        return f"renamed to '{self.mission.name}'", {}

    def _control_save(self, args: dict) -> tuple[str, dict]:
        assert self.sim is not None and self.mission is not None
        name = str(args.get("name") or "").strip()
        if name:
            self.mission.name = name[:80]
        self.mission.end_step = max(self.mission.end_step, self.sim.steps)
        try:
            path = self.mission.save(self.mission_dir)
        except OSError as exc:
            raise ValueError(f"could not save mission: {exc}") from exc
        self.saved_file = path.name
        self.is_dirty = False
        return f"saved to {path}", {"file": path.name}

    def _control_load(self, args: dict) -> tuple[str, dict]:
        self._refuse_on_hardware("load a mission (its replay would drive the robots)")
        if isinstance(args.get("mission"), dict):  # uploaded from the browser
            mission = Mission.from_dict(args["mission"])
            _refuse_real_replay(mission)
            self.start(mission.config, mission=mission, paused=True)
            self.is_dirty = True
            return f"loaded '{mission.name}'", {}
        path = resolve_mission_file(self.mission_dir, str(args.get("file") or ""))
        self.load_file(path, paused=True)
        assert self.mission is not None
        return f"loaded '{self.mission.name}' ({path.name})", {}

    def _control_new_session(self, args: dict) -> tuple[str, dict]:
        current = self.mission.config if self.mission is not None else None
        try:
            agents = int(args.get("agents", current.agents if current else 4))
            seed = int(args.get("seed", current.seed if current else 42))
            obstacles = int(args.get("random_obstacles", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("agents, seed, and random_obstacles must be integers") from exc
        embodiment = str(args.get("embodiment", current.embodiment if current else "point"))
        if not is_known(embodiment):
            raise ValueError(f"unknown robot model '{embodiment}'")
        backend = str(args.get("backend", current.backend if current else "sim2d"))
        if backend not in BACKENDS:
            raise ValueError(f"backend must be one of: {', '.join(BACKENDS)}")
        robots: list[str] = []
        if backend == "real":
            robots = parse_robot_addresses(args.get("robots", current.robots if current else []))
            agents = len(robots)
        if not 1 <= agents <= MAX_AGENTS:
            raise ValueError(f"agents must be between 1 and {MAX_AGENTS}")
        if not 0 <= obstacles <= MAX_RANDOM_OBSTACLES:
            raise ValueError(f"random_obstacles must be between 0 and {MAX_RANDOM_OBSTACLES}")
        source = str(args.get("map", "current"))
        if source not in ("current", "blank", "draw", "environment"):
            raise ValueError("map must be 'current', 'blank', 'draw', or 'environment'")

        if source == "environment":
            # A saved environment sets the size and grid, and its obstacles are kept.
            world = load_environment(self.environment_dir, str(args.get("environment") or ""))
        else:
            base = world_from_dict(current.world) if current else make_empty_world(12.0, 8.0, 0.25)
            # Keep reuses the current map as it is; Blank and Draw take the arena size.
            world = base if source == "current" else make_empty_world(*parse_arena(args, base))
        if obstacles:
            add_random_obstacles(world, n=obstacles, seed=seed)
        options = {
            "agents": agents,
            "seed": seed,
            "embodiment": embodiment,
            "backend": backend,
            "name": str(args.get("name") or "").strip() or None,
            "goal_tol": current.goal_tol if current else 0.15,
            "collision_mode": current.collision_mode if current else "slide",
            "robots": robots,
        }
        if source == "draw":
            self._pending_new = options
            self.hub.accepting_commands = False
            self.hub.begin_edit(world, cancellable=True)
            return "map editor open: draw the map, then press Start run", {}
        self._start_new(world, options)
        assert self.mission is not None
        if backend == "real":
            return f"started '{self.mission.name}'. {self.notice}", {}
        return f"started '{self.mission.name}'", {}

    def _real_start_notice(self) -> str:
        assert self.sim is not None
        starts = ", ".join(
            f"{a.name} ({a.state.pose.x:.2f}, {a.state.pose.y:.2f}) m"
            for a in self.sim.ants.values()
        )
        return f"Place the robots facing +x (right), bottom-left is (0, 0): {starts}."

    def _start_new(self, world: GridWorld, options: dict[str, Any]) -> None:
        config = SessionConfig(
            world=world_to_dict(world),
            agents=options["agents"],
            embodiment=options["embodiment"],
            seed=options["seed"],
            goal_tol=options["goal_tol"],
            collision_mode=options["collision_mode"],
            backend=options["backend"],
            robots=list(options.get("robots", [])),
            calibration=(
                load_calibration_file(self.calibration_file) if options["backend"] == "real" else {}
            ),
        )
        self.start(config, name=options["name"])
        if config.backend == "real":
            self.notice = self._real_start_notice()
            self.push()

    def _finish_new_session(self, world: GridWorld) -> None:
        options, self._pending_new = self._pending_new, None
        assert options is not None
        try:
            self._start_new(world, options)
        except ValueError as exc:
            self.hub.accepting_commands = self.sim is not None
            self.notice = f"New session failed: {exc}"
            self.push()

    def _control_save_environment(self, args: dict) -> tuple[str, dict]:
        """Save the current session's map (size, grid, obstacles) as a named environment."""
        assert self.mission is not None
        world = world_from_dict(self.mission.config.world)
        env = save_environment(
            self.environment_dir,
            str(args.get("name") or ""),
            world,
            description=str(args.get("description") or ""),
            overwrite=bool(args.get("overwrite", False)),
        )
        return f"saved environment '{env['name']}'", {"environment": env}

    def _control_cancel_edit(self, args: dict) -> tuple[str, dict]:
        if not self.is_editing:
            raise ValueError("the map editor is not open")
        self._pending_new = None
        self.hub.end_edit()
        self.hub.accepting_commands = self.sim is not None
        return "map editing cancelled", {}

    def close(self) -> None:
        self.hub.controls_enabled = False
        self.close_window()


def _refuse_real_replay(mission: Mission) -> None:
    if mission.config.backend == "real":
        raise ValueError(
            "this mission drove real robots; replaying it would move them again. "
            "Start a new mission with Real robots instead"
        )


def _adjust_note(requested: tuple[float, float], final: tuple[float, float], snap_note: str) -> str:
    """Explain why a robot is heading somewhere other than the requested point."""
    if math.dist(requested, final) <= 1e-6:
        return ""
    if snap_note:
        return f" ({snap_note}, so using the nearest reachable point)"
    rx, ry = requested
    return f" (moved from ({rx:.2f}, {ry:.2f}), which another robot already holds)"
