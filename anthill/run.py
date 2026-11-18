"""Offline swarm demo runner powering the `anthill run` CLI command."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from anthill.backends.sim2d import CollisionMode, Sim2DBackend
from anthill.chat import get_llm_model, make_llm_chat_handler
from anthill.core.ant import Ant
from anthill.core.embodiment import Embodiment
from anthill.core.task import Task, TaskStatus
from anthill.core.types import AntState, Pose
from anthill.embodiments import (
    make_diff_drive_robot,
    make_kiwi_robot,
    make_mecanum_robot,
    make_point_robot,
)
from anthill.planning.astar import plan as plan_astar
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

    viewer: WebViewer | None = None
    if cfg.web or cfg.draw:
        chat_handler = make_llm_chat_handler() if cfg.llm else None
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

    for a, goal in zip(ants, goals, strict=True):
        skill = NavigateSkill(
            world=world,
            planner=plan_astar,
            footprint_radius=footprint,
            goal_tol=cfg.goal_tol,
        )
        skill.start(a, goal)
        a.active_skill = skill

    tasks = [
        Task(id=f"task_{i}", goal=goal, status=TaskStatus.IN_PROGRESS)
        for i, goal in enumerate(goals)
    ]
    if viewer is not None:
        viewer.set_state(build_view_state(world, ants, tasks, paths, 0, 0.0))

    dt = 1.0 / 50.0
    steps_run = 0
    sim_time = 0.0
    loop_start = time.perf_counter()
    for _ in range(cfg.steps):
        steps_run += 1
        sim_time += dt
        commands = {}
        for a in ants:
            active = a.active_skill
            if active is not None and not active.done():
                obs = backend.get_observation(a.name)
                commands[a.name] = active.step(a, obs)
        backend.step(commands, dt)
        for a in ants:
            a.state = backend.get_state(a.name)
        for i, a in enumerate(ants):
            active = a.active_skill
            if active is not None and active.done():
                tasks[i].status = (
                    TaskStatus.COMPLETED if active.success() else TaskStatus.FAILED
                )
        if viewer is not None:
            viewer.set_state(
                build_view_state(world, ants, tasks, paths, steps_run, sim_time)
            )
        if cfg.realtime:
            elapsed = time.perf_counter() - loop_start
            if elapsed < dt:
                time.sleep(dt - elapsed)
            loop_start = time.perf_counter()
        if all(a.active_skill is not None and a.active_skill.done() for a in ants):
            break

    backend.close()

    successes = sum(
        1 for a in ants if a.active_skill is not None and a.active_skill.success()
    )
    if viewer is not None:
        viewer.set_state(build_view_state(world, ants, tasks, paths, steps_run, sim_time))
        if cfg.web_hold:
            print(
                f"Run finished: {successes}/{cfg.agents} agents reached their goals. "
                f"Web app still running at {viewer.url} (Ctrl+C to stop)."
            )
            viewer.hold()
        viewer.stop()

    return {
        "agents": cfg.agents,
        "steps": steps_run,
        "successes": successes,
        "success_rate": successes / cfg.agents if cfg.agents else 0.0,
        "viewer_url": viewer.url if viewer is not None else None,
    }
