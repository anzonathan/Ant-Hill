# Anthill Architecture

Anthill is the hardware-agnostic swarm framework in this repository
([github.com/anzonathan/Ant-Hill](https://github.com/anzonathan/Ant-Hill)). It separates
orchestration, planning, control, and simulation behind small protocols so the same
colony can run in pure NumPy (`sim2d`), MuJoCo (`mujoco`), Isaac Sim (`isaac`), or on
real robots (`real`).

## Layer map

```
            +---------------------------+
            |  Queen (slow loop)        |
            |  MockQueen / LLMQueen     |
            +-------------+-------------+
                          | Assignment[]
                          v
            +---------------------------+
            |  Colony coordinator       |
            |  claims, loops, metrics   |
            +------+-------------+------+
                   |             |
          Backend  |             |  Skill (fast loop)
                   v             v
        +------------------+  +------------------+
        | sim2d / mujoco / |  | navigate         |
        | isaac / real     |  | pick_place / VLA |
        +------------------+  +------------------+
                   |
                   v
        +------------------+
        | GridWorld/Trails |
        | occupancy,       |
        | pheromones,      |
        | task claims      |
        +------------------+
```

## Core objects

| Object | Location | Responsibility |
|--------|----------|----------------|
| `Pose`, `AntState`, `BodyCommand`, `Observation`, `Collision` | `anthill/core/types.py` | Backend-neutral state and commands |
| `Embodiment` | `anthill/core/embodiment.py` | Geometry, limits, joint map, IK/FK for kiwi/mecanum/diff/holonomic bases |
| `Task`, `Assignment` | `anthill/core/task.py` | Work items and Queen decisions |
| `Trails` | `anthill/core/trails.py` | Occupancy grid, pheromones, atomic task claim registry |
| `Ant` | `anthill/core/ant.py` | Per-robot runtime: state, active skill, current task, distance |
| `Colony` | `anthill/core/colony.py` | Owns backend/ants/trails; runs slow Queen loop and fast skill loop |
| `ColonyMetrics` | `anthill/core/metrics.py` | Success rate, makespan, path length, collisions, idle fraction, planning time |

## Control loops

`Colony.run` executes two nested rates:

- **Slow loop** (`replan_hz`, default `2 Hz`): calls `Queen.plan(snapshot, tasks)` and
  applies valid assignments.
- **Fast loop** (`control_hz`, default `50 Hz`): steps each active `Skill`, sends
  `BodyCommand`s to the backend, updates ant state, counts collisions, and finalizes
  completed skills.

Task claims are atomic through `Trails.claim_task`, so two ants can never execute the
same task. Completed tasks are never re-claimable.

```python
from anthill import Colony, MockQueen, Task
from anthill.backends.sim2d import Sim2DBackend
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.planning.astar import plan
from anthill.worlds import make_warehouse_world

world = make_warehouse_world()
emb = make_kiwi_robot()
backend = Sim2DBackend()
backend.reset(world, seed=42)
colony = Colony(backend=backend, trails=world.to_trails(), world=world, planner=plan)
colony.add_ant(emb, "ant_0", Pose(1, 1, 0))
metrics = colony.run(MockQueen("nearest_free"), [Task(id="t0", goal=(8, 8))])
```

## Backends

All backends implement `anthill.backends.base.Backend`:

```python
reset(world, seed) -> None
spawn(embodiment, name, pose) -> None
step(commands: dict[str, BodyCommand], dt) -> None
get_state(name) -> AntState
get_observation(name) -> Observation
check_collisions() -> list[Collision]
render() -> None
close() -> None
```

- `sim2d` is always available and is the CI reference backend.
- `mujoco` requires `uv sync --extra mujoco`; import never fails when MuJoCo is absent.
  It is used from scripts only (`examples/mujoco_lekiwi_demo.py`, run with `mjpython` on
  macOS); `anthill run --backend` accepts only `sim2d`. `get_observation` casts rays with
  `mujoco.mj_ray` using a unit direction (so distances are in metres) and the required
  `geomid` output array. Rays start inside the robot, so it excludes the robot's root body
  and steps past hits on its child bodies (wheels, arm links). Ranges match `sim2d` for
  the same world.
- `isaac` uses the `IsaacSimAdapter` bridge and does not require Isaac Sim at import time.
- `real` is the hardware integration point.

## Planners

Every planner uses `plan(world, starts, goals, footprint_radius, ...) -> dict[str, Path]`.

| Planner | Module | Notes |
|---------|--------|-------|
| A* | `anthill/planning/astar.py` | 8-connected grid, inflated footprint, fast baseline |
| RRT* | `anthill/planning/rrt_star.py` | Continuous sampling, rewiring, deterministic seed |
| Prioritized space-time | `anthill/planning/prioritized.py` | Reserves vertices and edges in time order |
| CBS | `anthill/planning/cbs.py` | Conflict tree with capped expansion and prioritized fallback |
| ACO | `anthill/planning/aco.py` | Pheromone-guided grid search, deterministic seed |

`NavigateSkill` accepts any planner with that signature. Passing `world` and `planner`
to `Colony` is enough to switch planners.

## Queens

`MockQueen` provides deterministic offline allocation strategies:

- `nearest_free`: greedy nearest idle ant per task.
- `round_robin`: stable rotating task order.
- `auction`: all ant/task bids sorted by distance.

`LLMQueen` wraps any `LLMClient` whose `complete_with_tools` returns
`[{"name": "assign_task", "arguments": {...}}]`. Tool calls are validated against the
live snapshot: ant must be idle, task must be pending and unclaimed, skill and target
must be valid. Any provider exception, malformed call, or invalid argument falls back
to `MockQueen`.

`OpenAICompatibleClient` works with OpenAI and Ollama's OpenAI-compatible endpoint.

## Web app

`anthill run --web` starts `anthill.viewer.WebViewer`. It runs the FastAPI app from
`anthill.server.create_app` on a background Uvicorn thread and serves the built React
frontend (`web/` -> `anthill/web_dist/`) on `http://127.0.0.1:8000/`.

- `SimHub` (in `anthill/server.py`) is the thread-safe state shared by the simulation
  loop and the server.
- `build_view_state(world, ants, tasks, paths, step, sim_time)` serializes a run frame.
  `WebViewer.set_state()` publishes it, and `WS /api/ws` pushes every new frame to the browser.
- `WebViewer.request_world(world)` (`--draw`) switches the UI to the map editor and blocks
  until the browser posts the map to `POST /api/world`. The server validates and clips it.
- `POST /api/chat/stream` runs `anthill.chat.OperatorAgent`. The LLM's tool calls
  (`move_robot`, `stop_robot`) are validated against their schema, then queued on
  `SimHub`. The session loop (`anthill.session.LiveSim`) validates each call against the world,
  applies it between steps, and returns the result. Reasoning, reply text, and tool
  progress stream to the browser as server-sent events. The snapshot sent to the model
  (`anthill.chat._context`) keeps only active goals, rounds coordinates to 2 decimals, and
  adds `world.center` and `world.corners`, because prompt tokens dominate latency on
  CPU-only local models and small models compute coordinates badly.
- One LLM round per successful command. When every tool call succeeds, `OperatorAgent`
  writes the progress lines itself (`_status_before`, `_status_after`) and ends the turn;
  only failures go back to the model. `confirm_with_llm=True` restores the model-written
  confirmation. `reasoning_effort` (default `"none"`, env `LLM_REASONING_EFFORT`) is sent
  with each request and dropped once if the provider rejects it.
- Guards that hold whatever the model does. Split by where the fact lives:
  - In `OperatorAgent` (knows the snapshot): robot names in the operator's message that
    are not in the world are answered without an LLM call; tool calls on unknown robots
    are not run and not retried; code-written status lines are stripped from chat history
    (`_strip_status`) so the model cannot copy them as fake results; a round with no tool
    call but status-like text raises a "did not call a tool" notice.
  - In `LiveSim._move` (knows the occupancy grid and other robots' goals): near-miss
    targets within `SNAP_DISTANCE` (1 m) of a reachable cell are moved there
    (`_reachable_target`); farther ones are rejected with the nearest free point; targets
    another robot already holds are moved to the nearest free cell at least
    `2 × footprint + 0.1 m` away (`_spread_target`). The result text explains any change.
- RL benchmark (`anthill.rl`, optional extra `rl`; full docs in `docs/RL_BENCHMARK.md`).
  `dynamics` defines obstacles as pure functions of time, and `ObstacleSchedule.world_at(t)`
  turns them into a `GridWorld`. `scenarios.make_scenario(level, seed)` is deterministic.
  `nav_env.AnthillNavEnv` steps `Sim2DBackend` at 50 Hz under a 10 Hz control step, calling
  `Sim2DBackend.update_obstacles` when obstacles change and `_push_out` when one lands on
  the robot. The reward's `GeodesicField` is rebuilt only when the *route map* (no movers)
  changes. `policies` gives every method the `act(obs, info)` interface (planners read the
  privileged `info["world"]`). `evaluate` runs fixed held-out episodes and reports success,
  SPL, collisions and decision time. Gymnasium is imported only by `anthill.rl` and
  `anthill rl-eval`.
- Keyboard teleop (`anthill.control.teleop`). `keys_to_drive` maps held keys to a `Drive`
  (fractions of top speed, so recordings do not depend on the embodiment); `PressTeleop`
  does the same for press-only MuJoCo key events. `LiveSim._drive` handles the
  `drive_robot` command: a non-zero drive cancels the robot's task and overrides its
  skill in `tick`; zero hands it back; `move_robot`/`stop_robot` clear it. `SimHub.teleop`
  (`POST /api/teleop`) forwards only changes as commands and treats repeats as
  heartbeats; `MissionRunner.run_frame` queues a stop for robots whose heartbeat is older
  than `SimHub.TELEOP_TIMEOUT` (0.5 s). Because drives go through the command queue, they
  are recorded and replayed like chat commands.
- Backends per session. `SessionConfig.backend` is `sim2d` or `mujoco`; `build_session`
  builds the robots from `anthill.robots.make_embodiment(config.embodiment)` (built-in
  shapes, profiles, or `urdf:<path>` models with a generic profile). The MuJoCo backend
  runs headless, so keyframes (`copy.deepcopy(LiveSim)`, which copies `MjModel`/`MjData`
  exactly) never hold a window. `MuJoCoBackend.spawn` defers the scene build to first use
  and `mjcf._compile_urdf_to_mjcf` caches compiles by file and mtime.
- `anthill.backends.mujoco_window.MuJoCoWindow`, owned by `MissionRunner` (not the sim),
  keeps its own model copy and mirrors the session's `qpos`/`qvel` at about 30 Hz, so
  seeking through a mission does not reopen it; a new session does. Its key callback
  feeds a `PressTeleop` that queues `drive_robot` commands. Without `mjpython` on macOS,
  `launch_passive` fails and the runner shows `MJPYTHON_HINT` as the session notice.
- `anthill.robots` lists models (`GET /api/robot-models`) and stores uploads
  (`POST /api/robot-models`, JSON with base64 files, so no multipart dependency).
  `check_loads` compiles a model strictly, because the scene builder otherwise falls
  back to a placeholder sphere with only a printed warning.
- `GET /api/llm-models` lists the provider's models (`OperatorAgent.list_models`, i.e.
  `GET /v1/models`) and `POST /api/llm-model` switches `OperatorAgent.model` on the running
  server (`SimHub.set_model`). The web chat header renders this as a model selector.
- A* plans ignore other robots, so two ants on crossing paths can block each other.
  `LiveSim` handles this in two places. `move_robot` first plans around the other
  robots' current positions (`LiveSim._plan_around_robots`, which inflates each robot by
  its footprint plus the mover's), and falls back to the plain A* path. Each tick,
  `LiveSim._unstick` checks every navigating ant: if it has moved less than
  `STALL_DIST` (0.05 m) in `STALL_STEPS` (50 steps, 1 s), it replans around the robots
  and swaps the path in with `NavigateSkill.replan`. The task and its `max_steps` budget
  are kept. The detour depends only on sim state, so mission replay stays deterministic.
- `anthill.task_history.TaskHistory` records each task's status changes (with reasons)
  and its robot's trajectory at 10 Hz. `GET /api/tasks` and `GET /api/tasks/{id}` serve
  it for the per-task replay in the UI.
- `anthill.session.MissionRunner` drives the web app's session. Each frame it handles
  mission controls (`POST /api/session/{action}`), records chat tool calls with their
  step, replays recorded commands, keeps a keyframe (a deep copy of `LiveSim`) every 250
  steps, and pushes the state with a `session` field. `anthill.mission` defines the
  mission file (setup, commands, checkpoints). Replay relies on the simulation being
  deterministic for a given setup and seed.
- `anthill.llm_log.LLMCallLog` writes one JSONL record per LLM call and per tool call.
  Summarize or sample a log with `anthill logs`.
- The web app stays up after the run until Ctrl+C (`RunConfig.web_hold`, default `True`),
  and the sim keeps stepping so chat commands still move robots.
  `--no-browser` skips auto-open.
- `--realtime` (implied by `--web`) throttles the fast loop to wall-clock 50 Hz.

The frontend uses shadcn/ui on Tailwind CSS v4 with the Anthill brand theme
(`web/src/styles/anthill-theme.css`). The canvas resolves its colors from the theme's CSS
variables (`web/src/palette.ts`), so it follows light and dark mode.
The web app is independent of the simulation backend.

## Evaluation

- `anthill.eval.scenarios.get_scenario(name, seed)` builds `empty`, `warehouse`,
  `cluttered`, and `corridor` scenarios with deterministic starts, goals, and tasks.
- `anthill.eval.benchmarks.run_benchmarks(csv, seed)` runs every planner x Queen
  combination and records success, collisions, makespan, path length, and planning time.
- `uv run anthill run ...` runs a navigation swarm.
- `uv run anthill bench --csv results.csv` writes benchmark rows.

## Reproducibility and testing

- No global RNG: every sampler accepts `seed` or a `numpy.random.Generator`.
- Core behavior is testable offline with `sim2d`; optional extras are skipped cleanly.
- CI runs `ruff`, `mypy`, and `pytest` on Python 3.10–3.12.

## Extension points

1. Add an embodiment in `anthill/embodiments/` returning an `Embodiment`.
2. Add a planner in `anthill/planning/` with the shared signature.
3. Add a backend in `anthill/backends/` implementing `Backend`.
4. Add a skill in `anthill/skills/` implementing `Skill`.
5. Add a Queen in `anthill/queen/` implementing `Queen.plan`.
