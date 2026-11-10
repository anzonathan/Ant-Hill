# Anthill & Hive Mind: Hardware-Agnostic LLM Robot Swarms

**Anthill** is an open-source Python framework for hardware-agnostic robot swarms coordinated by an LLM orchestrator (`Queen`), executing classical or VLA/WAM `Skill` policies across unified `sim2d` (pure NumPy) and `mujoco` (3D physics) backends.

## Anthill Installation

```bash
# Core + dev tooling (sim2d only, no GPU or MuJoCo required)
pip install -e ".[dev]"

# Optional 3D MuJoCo backend
pip install -e ".[dev,mujoco]"

# Optional OpenAI-compatible / Ollama LLMQueen adapter
pip install -e ".[dev,llm]"
```

## Anthill Quickstart (Working Now — Milestone 1 Core Abstractions)

```python
import numpy as np
from anthill import DriveType, Embodiment, Pose, Trails

# 1. Hardware-agnostic robot embodiment with inverse/forward kinematics
kiwi = Embodiment(name="kiwi_bot", drive=DriveType.KIWI, wheel_radius=0.05, wheel_base=0.15)
wheel_omegas = kiwi.body_to_wheel_velocities(vx=0.4, vy=0.2, wz=0.5)
vx, vy, wz = kiwi.wheel_to_body_velocities(wheel_omegas)

# 2. Shared stigmergic world state: occupancy, pheromones, and atomic task claims
trails = Trails(width=10.0, height=10.0, resolution=0.25)
trails.deposit(2.5, 3.0, amount=1.0)
trails.evaporate(rate=0.1)
assert trails.claim_task("task-1", "ant-0") is True
assert trails.claim_task("task-1", "ant-1") is False
```

## Planned End-to-End Colony API (Milestones 2–4)

```python
# Planned (Milestones 2-4):
# from anthill import Colony, MockQueen, Task, Trails, make_backend
# from anthill.embodiments import make_kiwi_robot
# from anthill.worlds import make_warehouse_world
#
# world = make_warehouse_world()
# backend = make_backend("sim2d")  # or "mujoco"
# backend.reset(world, seed=42)
# colony = Colony(backend=backend, trails=Trails(world.width, world.height))
# metrics = colony.run(MockQueen("nearest_free"), tasks=[Task(id="t1", goal=(8.0, 6.0))])
```

## Anthill Roadmap

- [x] **Milestone 1 — Scaffold**: Repo layout, `pyproject.toml`, CI, core dataclasses (`Embodiment`, `Pose`, `BodyCommand`, `AntState`, `Observation`, `Collision`, `Task`, `Assignment`, `Trails`, `Ant`, `Colony`), Protocols (`Backend`, `Skill`, `Queen`).
- [ ] **Milestone 2 — sim2d + kinematics**: `Sim2DBackend`, Matplotlib renderer, embodiments, IK tests.
- [ ] **Milestone 3 — Planning + navigate skill**: 8-connected A* with footprint inflation, path follower, single-robot demo.
- [ ] **Milestone 4 — Colony + MockQueen**: Slow/fast loops, task claims, 8-robot demo, metrics.
- [ ] **Milestone 5 — Multi-agent planning**: RRT*, prioritized space-time, CBS, ACO, benchmarks, and CLI.
- [ ] **Milestone 6 — MuJoCo backend**: Placeholder MJCF robot, parity test, passive viewer.
- [ ] **Milestone 7 — LLMQueen**: Tool schema, validation, `MockQueen` fallback, OpenAI/Ollama client adapter, fake-client tests.
- [ ] **Milestone 8 — Docs and examples**: Architecture docs, examples, final polish.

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

- [Architecture](docs/ARCHITECTURE.md)
- [Setup](docs/SETUP.md)
- [API](docs/API.md)
