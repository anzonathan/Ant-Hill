# Anthill: Hardware-Agnostic LLM Robot Swarms

**Anthill** is an open-source Python framework for hardware-agnostic robot swarms coordinated by an LLM orchestrator (`Queen`), executing classical or VLA/WAM `Skill` policies across unified `sim2d` (pure NumPy), `mujoco` (3D physics), and `isaac` (`anthill.adapters.isaac_sim`) backends.

## Anthill Installation (`uv`)

```bash
# Core + dev tooling (sim2d only, no GPU or MuJoCo required)
uv sync --dev

# Optional 3D MuJoCo backend
uv sync --dev --extra mujoco

# LLM chat (`--web --llm`) and LLMQueen need no extra: `openai` is a core dependency.
# Point them at Ollama (default, http://localhost:11434) or set LLM_PROVIDER / LLM_MODEL /
# LLM_BASE_URL / LLM_API_KEY for another OpenAI-compatible endpoint.

# Run lint, typecheck, and tests
uv run ruff check .
uv run mypy anthill
uv run pytest
```

## Web App (FastAPI + React)

`anthill run --web` starts a FastAPI server (`anthill/server.py`, run by Uvicorn) that
serves the React frontend in `web/`. The UI is built with the
[Astryx](https://www.npmjs.com/package/@astryxdesign/core) design system and the
`neutral` theme. Build the frontend once, and again after you change it (Node 20+ and pnpm 10):

```bash
pnpm -C web install
pnpm -C web build   # outputs to anthill/web_dist/, which the server serves
```

For frontend development, run the simulator and the Vite dev server side by side.
Vite proxies `/api` (HTTP and WebSocket) to the server on port 8000:

```bash
uv run anthill run --web --no-browser          # terminal 1
pnpm -C web dev                                # terminal 2, open the printed URL
```

API: `GET /api/state`, `WS /api/ws` (live state push), `POST /api/world` (map editor),
`POST /api/chat`, `GET /api/llm-status`, `GET /api/health`. Interactive docs are at `/api/docs`.
Frontend conventions (template-first, no raw `<div>`, tokens over hex) are in
`web/AGENTS.md`. Check them with `pnpm -C web doctor`.

## Anthill Quickstart (Milestones 1–8 Complete)

```python
from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import make_empty_world, add_random_obstacles

world = make_empty_world(width=12.0, height=8.0)
add_random_obstacles(world, n=6, seed=42)  # or draw a map with `anthill run --draw`

summary = run_swarm(RunConfig(agents=4, seed=42), world=world)
print(summary)  # {'agents': 4, 'steps': ..., 'successes': 4, 'success_rate': 1.0}
```

## Command Line

```bash
# N agents on a WxH grid with random obstacles
uv run anthill run --agents 4 --grid 12 8 --random-obstacles 6 --seed 42

# Choose embodiment (point | kiwi | diff | mecanum) and watch it in the browser
uv run anthill run --agents 2 --embodiment kiwi --grid 8 6 --web

# Draw walls/obstacles in the browser map editor, then press "Start run"
uv run anthill run --draw --agents 3 --grid 12 8

# Load a saved world layout (JSON)
uv run anthill run --agents 4 --obstacle-file world.json

# Live browser viewer on http://127.0.0.1:8000
uv run anthill run --agents 6 --random-obstacles 8 --web

# Expose the web app on your LAN without opening a browser
uv run anthill run --web --host 0.0.0.0 --port 8000 --no-browser

# Benchmark every planner x Queen combination
uv run anthill bench --csv results.csv
```

`--web` opens a live canvas view of robots, obstacles, goals, and planned paths, with
replay controls and LLM chat. It throttles the simulation to 50 Hz so motion is
watchable. The app keeps running after the run finishes, so you can replay it; press
Ctrl+C to stop. Use `--no-browser` on headless machines and open the printed URL.
There are no desktop GUI windows: all visualization and map editing happen in the browser.

More runnable examples: `examples/navigation_demo.py`, `examples/colony_demo.py`,
`examples/planning_demo.py`, and `examples/llm_queen_demo.py`.

Map editor (`--draw`, implies `--web`): pick **Wall** (drag a rectangle), **Obstacle**
(click to place a circle of the chosen radius), or **Erase** (click an obstacle).
`Random +5`, `Undo` (Ctrl/Cmd+Z), and `Clear` edit in bulk. Shortcuts: `W`, `O`, `E`.
**Save map** downloads JSON you can reuse with `--obstacle-file`, and the **Load map**
file picker opens one. **Start run** sends the map to the simulator and begins the run.
`--random-obstacles` and `--obstacle-file` seed the editor with a starting map.

## Colony API

```python
from anthill import Colony, MockQueen, Task
from anthill.backends.sim2d import Sim2DBackend
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.planning.astar import plan
from anthill.worlds import make_warehouse_world

world = make_warehouse_world()
emb = make_kiwi_robot()
backend = Sim2DBackend()  # or make_backend("mujoco")
backend.reset(world, seed=42)

colony = Colony(
    backend=backend,
    trails=world.to_trails(inflation_radius=emb.footprint_radius),
    world=world,
    planner=plan,
)
colony.add_ant(emb, "ant_0", Pose(1.0, 1.0, 0.0))
metrics = colony.run(MockQueen("nearest_free"), tasks=[Task(id="t1", goal=(8.0, 6.0))])
print(metrics.success_rate, metrics.makespan)
```

## Anthill Roadmap

- [x] **Milestone 1 — Scaffold**: Repo layout, `pyproject.toml`, CI, core dataclasses (`Embodiment`, `Pose`, `BodyCommand`, `AntState`, `Observation`, `Collision`, `Task`, `Assignment`, `Trails`, `Ant`, `Colony`), Protocols (`Backend`, `Skill`, `Queen`).
- [x] **Milestone 2 — sim2d + kinematics**: `Sim2DBackend`, embodiments, IK tests, plus `IsaacSimAdapter` (`anthill/adapters/isaac_sim.py`).
- [x] **Milestone 3 — Planning + navigate skill**: 8-connected A* with footprint inflation, pure-pursuit `NavigateSkill`, N-agent demo, browser map editor, `anthill run` CLI.
- [x] **Milestone 4 — Colony + MockQueen**: Slow/fast loops, task claims, 8-robot demo, metrics.
- [x] **Milestone 5 — Multi-agent planning**: RRT*, prioritized space-time, CBS, ACO, benchmarks, and CLI.
- [x] **Milestone 6 — MuJoCo backend**: Placeholder MJCF robot, parity test, passive viewer.
- [x] **Milestone 7 — LLMQueen**: Tool schema, validation, `MockQueen` fallback, OpenAI/Ollama client adapter, fake-client tests.
- [x] **Milestone 8 — Docs and examples**: Architecture docs, examples, final polish.

## Docs

- [Anthill Architecture](docs/ANTHILL_ARCHITECTURE.md)
