"""Swarm demo runner powering the `anthill run` CLI command."""

from __future__ import annotations

from dataclasses import dataclass, field

from anthill.backends.sim2d import CollisionMode
from anthill.chat import get_llm_model, make_llm_chat_handler
from anthill.llm_log import LLMCallLog, new_run_id
from anthill.mission import DEFAULT_MISSION_DIR, SessionConfig
from anthill.session import (
    LiveSim,
    MissionRunner,
    build_session,
)
from anthill.viewer import WebViewer
from anthill.worlds.builder import add_random_obstacles, make_empty_world, world_to_dict
from anthill.worlds.grid import GridWorld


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
    # MuJoCo sessions in the web app also open a native 3D window (needs mjpython on macOS).
    mujoco_window: bool = True
    # With the web app on, keep serving after the run until Ctrl+C.
    web_hold: bool = True
    realtime: bool = False
    llm: bool = False
    draw: bool = False
    # JSONL log of every LLM call (prompt, chain of thought, tool calls, tokens, latency).
    # None with `llm=True` writes to logs/llm/<timestamp>_<run_id>.jsonl.
    llm_log: str | None = None
    run_id: str | None = None
    # Web mode: start by replaying this saved mission instead of a fresh session.
    mission: str | None = None
    # Where the mission panel saves and lists missions.
    mission_dir: str = DEFAULT_MISSION_DIR
    # backend "real": one MasterPi bridge address ("host" or "host:port") per robot.
    robots: list[str] = field(default_factory=list)
    # backend "real": per-robot calibration keyed by "host:port" (calibration.json).
    calibration: dict[str, dict] = field(default_factory=dict)
    # Where real robots started from the web app's New mission dialog read calibration.
    calibration_file: str = "calibration.json"


def run_swarm(cfg: RunConfig, world: GridWorld | None = None) -> dict:
    """Run an N-agent navigation demo and return a summary dict.

    Args:
        cfg: Run configuration.
        world: Optional prebuilt world (e.g. loaded from JSON).
            If None, an empty world of `cfg.width` x `cfg.height` is created.

    With `cfg.draw`, the web viewer opens in map-editor mode first (implies `cfg.web`);
    the run starts once the user presses "Start run" in the browser.
    """
    if cfg.backend not in ("sim2d", "mujoco", "real"):
        raise ValueError("`run_swarm` supports the 'sim2d', 'mujoco', and 'real' backends.")
    if cfg.backend == "real":
        if not (cfg.web or cfg.draw):
            raise ValueError("the real backend runs in the web app: add --web")
        if not cfg.robots:
            raise ValueError("the real backend needs one --robot HOST per physical robot")
        cfg.realtime = True  # robots move in wall-clock time
        cfg.agents = len(cfg.robots)

    world = world if world is not None else make_empty_world(cfg.width, cfg.height, cfg.resolution)
    if cfg.random_obstacles > 0:
        add_random_obstacles(world, n=cfg.random_obstacles, seed=cfg.seed)

    run_id = cfg.run_id or new_run_id()
    call_log: LLMCallLog | None = None
    if cfg.llm:
        call_log = LLMCallLog(cfg.llm_log, run_id) if cfg.llm_log else LLMCallLog.for_run(run_id)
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

    config = SessionConfig(
        world=world_to_dict(world),
        agents=cfg.agents,
        embodiment=cfg.embodiment,
        seed=cfg.seed,
        goal_tol=cfg.goal_tol,
        collision_mode=cfg.collision_mode,
        backend=cfg.backend,
        robots=list(cfg.robots),
        calibration=dict(cfg.calibration),
    )
    if viewer is None:
        return _run_headless(cfg, config, run_id, call_log)

    hub = viewer.hub
    runner = MissionRunner(
        hub,
        cfg.mission_dir,
        run_id=run_id,
        show_mujoco_window=cfg.mujoco_window,
        calibration_file=cfg.calibration_file,
    )
    try:
        if cfg.mission:
            runner.load_file(cfg.mission)
            print(f"Replaying mission '{runner.mission.name}' ({cfg.mission})")  # type: ignore[union-attr]
        else:
            runner.start(config)
        first = runner.sim
        assert first is not None
        initial_skills = {a.name: a.active_skill for a in first.ants.values()}

        def all_initial_done() -> bool:
            # Real robots start with no goals: go straight to serving chat and teleop.
            return all(s is None or s.done() for s in initial_skills.values())

        while runner.sim is first and first.steps < cfg.steps and not all_initial_done():
            runner.run_frame(realtime=cfg.realtime)
        successes = sum(1 for s in initial_skills.values() if s is not None and s.success())
        steps_run = first.steps

        if cfg.web_hold:
            if cfg.backend == "real":
                starts = ", ".join(
                    f"{a.name} at ({a.state.pose.x:.1f}, {a.state.pose.y:.1f}) m facing +x"
                    for a in first.ants.values()
                )
                print(
                    f"Driving {len(first.ants)} real robot(s): {starts}. Place them there, "
                    f"then use chat or the Drive panel at {viewer.url} (Ctrl+C stops them)."
                )
            else:
                print(
                    f"Run finished: {successes}/{len(initial_skills)} agents reached their "
                    f"goals. Web app still running at {viewer.url}; chat commands and the "
                    "mission panel keep working (Ctrl+C to stop)."
                )
            try:
                while True:
                    runner.run_frame(realtime=True)
            except KeyboardInterrupt:
                pass
    finally:
        hub.stop_accepting()
        runner.close()
        if runner.sim is not None:
            runner.sim.backend.close()
            runner.push()
        viewer.stop()

    agents = len(initial_skills)
    return {
        "run_id": run_id,
        "llm_log": str(call_log.path) if call_log is not None else None,
        "agents": agents,
        "steps": steps_run,
        "successes": successes,
        "success_rate": successes / agents if agents else 0.0,
        "viewer_url": viewer.url,
    }


def _run_headless(
    cfg: RunConfig, config: SessionConfig, run_id: str, call_log: LLMCallLog | None
) -> dict:
    """No web app: run the initial goals until done or `cfg.steps`, then summarize."""
    sim = build_session(config)
    initial_skills = {a.name: a.active_skill for a in sim.ants.values()}
    try:
        while sim.steps < cfg.steps and not all(
            s is not None and s.done() for s in initial_skills.values()
        ):
            sim.tick(None, None, realtime=cfg.realtime)
    finally:
        sim.backend.close()
    successes = sum(1 for s in initial_skills.values() if s is not None and s.success())
    return {
        "run_id": run_id,
        "llm_log": str(call_log.path) if call_log is not None else None,
        "agents": cfg.agents,
        "steps": sim.steps,
        "successes": successes,
        "success_rate": successes / cfg.agents if cfg.agents else 0.0,
        "viewer_url": None,
    }


# Backwards-compatible name used by tests and older scripts.
_LiveSim = LiveSim
