# Hive Mind: LLM-Driven Multi-Agent Orchestration

Multi-agent path planning prototype. LLM coordinates swarm behavior in Gazebo simulation.

## Architecture

```
Chat UI <-> FastAPI <-> LLM Orchestrator <-> Hive Brain <-> ROS2/Gazebo
                              |                   |
                        Strategy Layer     Shared State DB
```

## Quick Start (Ubuntu)

```bash
# 1. Setup (installs ROS2 + Gazebo + deps)
./scripts/setup_ubuntu.sh

# 2. Start Ollama
ollama serve &

# 3. Launch everything
./scripts/start.sh
```

**Open:** `src/frontend/index.html`

## Demo

Type in chat:
- `"Agent 1 go to warehouse A"`
- `"Send all agents to charging station"`
- `"Avoid the red zone"`

## Tech Stack

| Layer | Tool |
|-------|------|
| Sim | Gazebo + ROS2 Humble |
| Agents | Python ROS2 nodes |
| Brain | Python (networkx) |
| LLM | Ollama (ibm/granite4:3b) |
| Backend | FastAPI + WebSocket |
| Frontend | Vanilla JS |

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Setup](docs/SETUP.md)
- [API](docs/API.md)
