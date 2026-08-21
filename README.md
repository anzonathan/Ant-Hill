# Hive Mind: LLM-Driven Multi-Agent Orchestration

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
