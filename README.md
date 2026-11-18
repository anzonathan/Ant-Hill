# Anthill & Hive Mind: Hardware-Agnostic LLM Robot Swarms

**Anthill** is an open-source Python framework for hardware-agnostic robot swarms coordinated by an LLM orchestrator (`Queen`), executing classical or VLA/WAM `Skill` policies across unified `sim2d` (pure NumPy), `mujoco` (3D physics), and `isaac` (`anthill.adapters.isaac_sim`) backends.

## Anthill Installation (`uv`)

```bash
# Core + dev tooling (sim2d only, no GPU or MuJoCo required)
uv sync --dev

# Optional 3D MuJoCo backend
uv sync --dev --extra mujoco

# Optional OpenAI-compatible / Ollama LLMQueen adapter
uv sync --dev --extra llm

# Run lint, typecheck, and tests
uv run ruff check .
uv run mypy anthill
uv run pytest
```

## Anthill Quickstart (Milestones 1–8 Complete)

```python
from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import make_empty_world, add_random_obstacles

world = make_empty_world(width=12.0, height=8.0)
add_random_obstacles(world, n=6, seed=42)  # or draw walls interactively

summary = run_swarm(RunConfig(agents=4, seed=42), world=world)
print(summary)  # {'agents': 4, 'steps': ..., 'successes': 4, 'success_rate': 1.0}
```

## Command Line

```bash
# N agents on a WxH grid with random obstacles
uv run anthill run --agents 4 --grid 12 8 --random-obstacles 6 --seed 42

# Choose embodiment (point | kiwi | diff | mecanum), render live, save a GIF
uv run anthill run --agents 2 --embodiment kiwi --grid 8 6 --render --gif out.gif

# Interactively draw walls/obstacles, then run
uv run anthill run --draw --agents 3

# Load a saved world layout (JSON)
uv run anthill run --agents 4 --obstacle-file world.json

# Live browser viewer on http://127.0.0.1:8000
uv run anthill run --agents 6 --random-obstacles 8 --web

# Keep viewer open after the run, or expose it on your LAN
uv run anthill run --web --hold
uv run anthill run --web --host 0.0.0.0 --port 8000 --no-browser

# Benchmark every planner x Queen combination
uv run anthill bench --csv results.csv
```

`--web` opens a live canvas view of robots, obstacles, goals, and planned paths.
It uses only the Python standard library and throttles the simulation to 50 Hz so
motion is watchable. Use `--no-browser` on headless machines and open the printed URL.

More runnable examples: `examples/navigation_demo.py`, `examples/colony_demo.py`,
`examples/planning_demo.py`, and `examples/llm_queen_demo.py`.

Interactive editor controls: `click` = circle obstacle, `drag` = rectangular wall,
`r` = add 5 random obstacles, `c` = clear, `q`/`Enter` = run.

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
backend = Sim2DBackend(headless=True)  # or make_backend("mujoco")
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
- [x] **Milestone 2 — sim2d + kinematics**: `Sim2DBackend`, Matplotlib renderer, embodiments, IK tests, plus `IsaacSimAdapter` (`anthill/adapters/isaac_sim.py`).
- [x] **Milestone 3 — Planning + navigate skill**: 8-connected A* with footprint inflation, pure-pursuit `NavigateSkill`, N-agent demo, interactive obstacle/wall editor, `anthill run` CLI.
- [x] **Milestone 4 — Colony + MockQueen**: Slow/fast loops, task claims, 8-robot demo, metrics.
- [x] **Milestone 5 — Multi-agent planning**: RRT*, prioritized space-time, CBS, ACO, benchmarks, and CLI.
- [x] **Milestone 6 — MuJoCo backend**: Placeholder MJCF robot, parity test, passive viewer.
- [x] **Milestone 7 — LLMQueen**: Tool schema, validation, `MockQueen` fallback, OpenAI/Ollama client adapter, fake-client tests.
- [x] **Milestone 8 — Docs and examples**: Architecture docs, examples, final polish.

---

# Legacy Prototype: Hive Mind Dashboard

Industrial autonomous systems dashboard. LLM coordinates 6-agent swarm with AI command chat, dark/light mode, and real-time trajectory visualization.

## Architecture

```
Svelte UI (port 3000) <-> FastAPI (port 8000) <-> Ollama (port 11434)
        |                       |
   WebSocket proxy        A* Pathfinding
        |                       |
   Theme engine           Agent control
```

## Quick Start

```bash
# 1. Install deps
pip install -r requirements.txt

# 2. Start Ollama (if not running)
ollama serve &

# 3. Start backend (port 8000)
uvicorn src.backend.server_2d:app --host 0.0.0.0 --port 8000

# 4. Start frontend (port 3000)
cd src/frontend-svelte
pnpm install
pnpm dev
```

**Open:** http://localhost:3000

## Commands

Type in chat:
- `"send all idle to warehouse_a"` - dispatch all to zone
- `"agent 1 go to charging"` - single agent
- `"patrol warehouse_a warehouse_b depot"` - multi-stop
- `"stop"` / `"halt"` - e-stop all agents
- `"scout the area"` - spread agents
- `"report status"` - agent states

Or **click the grid** to dispatch nearest idle agent.

## Design System

| Token | Hex | Use |
|-------|-----|-----|
| Safety Orange | `#FF5A00` | Hazards, e-stops, critical |
| Cyber Cyan | `#00E5FF` | AI reasoning, trajectories |
| Deep Slate | `#1A1D20` | Dark mode background |
| Panel Slate | `#2A2F35` | Dark mode panels |
| Signal White | `#F5F6F8` | Dark mode text / Light bg |
| Steel Gray | `#7A828A` | Light mode borders |

Toggle dark/light mode via header button.

## Tech Stack

| Layer | Tool |
|-------|------|
| Frontend | Svelte + TypeScript |
| Design | Industrial Autonomous Systems |
| Backend | FastAPI + WebSocket |
| LLM | Ollama (gemma3:1b) |
| Pathfinding | A* (Python) |
| Styling | CSS custom properties |

## Project Structure

```
├── src/
│   ├── backend/
│   │   └── server_2d.py          # FastAPI + sim engine
│   ├── frontend-svelte/          # Svelte app
│   │   ├── src/
│   │   │   ├── app.css           # Design tokens
│   │   │   ├── lib/
│   │   │   │   ├── stores.ts     # State + WebSocket
│   │   │   │   ├── WorldCanvas.svelte
│   │   │   │   ├── AgentPanel.svelte
│   │   │   │   └── ChatPanel.svelte
│   │   │   └── routes/
│   │   │       └── +page.svelte  # Main layout
│   │   └── package.json
│   └── ros2_nodes/               # ROS2 (optional)
├── simulation/                   # Gazebo (optional)
├── docs/
└── requirements.txt
```

## Docs

- [Anthill Architecture](docs/ANTHILL_ARCHITECTURE.md)
- [Legacy Dashboard Architecture](docs/ARCHITECTURE.md)
- [Setup](docs/SETUP.md)
- [API](docs/API.md)
