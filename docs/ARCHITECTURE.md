# Architecture

## System Overview

Hive Mind orchestrates multiple robots via LLM-driven task allocation. User speaks natural language -> LLM interprets intent -> Hive Brain plans paths -> Agents execute in Gazebo.

## Data Flow

```
User Input (chat)
     |
     v
[LLM Orchestrator]
     |
     +-- Parse intent (goto, patrol, avoid, swarm)
     +-- Extract targets, constraints
     +-- Generate strategy JSON
     |
     v
[Hive Brain]
     |
     +-- Validate against world state
     +-- Assign agents to tasks
     +-- Compute paths (A*/RRT)
     +-- Publish waypoints
     |
     v
[Agent Nodes] x N
     |
     +-- Receive waypoints
     +-- Execute in Gazebo
     +-- Report position
     |
     v
[State Broadcast] -> Chat UI updates
```

## Components

### 1. Hive Brain (`hive_brain.py`)

Central coordinator. Maintains shared state.

```python
class HiveBrain:
    agents: dict[str, AgentState]    # id -> state
    world_map: OccupancyGrid         # obstacles, zones
    task_queue: list[Task]           # pending assignments
    strategy: str                    # current LLM strategy
```

**Responsibilities:**
- Merge agent position reports
- Validate LLM decisions against world constraints
- Publish waypoint commands to agents
- Detect conflicts, deadlocks

### 2. Agent Node (`agent_node.py`)

One per robot. Thin wrapper around Gazebo control.

```python
class AgentNode:
    agent_id: str
    position: Vec3
    goal: Vec3 | None
    path: list[Vec3]
    status: str  # idle | moving | stuck | done
```

**Topics:**
- `/hive/agent/{id}/state` (publish): position, status
- `/hive/agent/{id}/waypoint` (subscribe): next goal
- `/hive/agent/{id}/cmd_vel` (publish): velocity

### 3. LLM Orchestrator (`orchestrator.py`)

Translates natural language to structured decisions.

**Input:** `"Send agents 1 and 2 to zone A, avoid the red area"`

**Output:**
```json
{
  "tasks": [
    {"agent": "agent_1", "goal": [10, 5], "constraints": ["avoid:red_zone"]},
    {"agent": "agent_2", "goal": [12, 5], "constraints": ["avoid:red_zone"]}
  ],
  "strategy": "parallel_dispatch",
  "reasoning": "Zone A accessible from south corridor"
}
```

### 4. World State

Shared between all components.

```yaml
agents:
  agent_1:
    position: [0, 0]
    status: idle
    battery: 100
  agent_2:
    position: [5, 0]
    status: moving
    battery: 87

zones:
  warehouse_a: {x: 10, y: 5, type: target}
  red_zone: {x: 7, y: 3, type: no_go}
  charging: {x: 0, y: 10, type: resource}

obstacles:
  - {type: wall, from: [3,0], to: [3,8]}
  - {type: pillar, at: [6,4], radius: 0.5}
```

## Communication

| From | To | Protocol | Data |
|------|-----|----------|------|
| Chat UI | Backend | WebSocket | User messages |
| Backend | LLM | HTTP | Prompt + context |
| LLM | Backend | HTTP | Strategy JSON |
| Backend | Hive Brain | ROS2 topic | Commands |
| Hive Brain | Agents | ROS2 topic | Waypoints |
| Agents | Hive Brain | ROS2 topic | State reports |
| Hive Brain | Chat UI | WebSocket | Status updates |

## Path Planning

Hive Brain uses:
- **A*** for static obstacle avoidance
- **ORCA** for inter-agent collision avoidance
- **Potential fields** for no-go zone repulsion

LLM can override:
- Agent assignment
- Priority ordering
- Strategy selection (swarm vs individual)

## LLM Config

Default: Ollama with granite4b (local, no API key).

```yaml
llm:
  provider: ollama
  model: granite4b
  base_url: http://localhost:11434
```

Switch to OpenAI:
```yaml
llm:
  provider: openai
  model: gpt-4
```

Docker uses `host.docker.internal` to reach Mac's Ollama.

## Failure Modes

| Failure | Recovery |
|---------|----------|
| Agent stuck | Hive Brain re-route or reassign |
| LLM bad output | Hive Brain validates, rejects invalid goals |
| Agent disconnected | Hive Brain marks as offline, reassigns tasks |
| Collision imminent | ORCA protocol takes over, LLM paused |

## Extensibility

- Add new agent types (drone, rover) via new ROS2 node
- Add new zone types (dynamic obstacles, humans)
- Swap LLM provider (OpenAI -> Ollama -> local model)
- Add multi-floor with elevator coordination
