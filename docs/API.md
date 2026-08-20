# API Reference

## Environment

```bash
# Docker Compose sets these automatically
LLM_PROVIDER=ollama
LLM_MODEL=granite4b
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

## WebSocket Protocol

Connect: `ws://localhost:8000/ws`

### Client -> Server

**User message:**
```json
{
  "type": "user_message",
  "content": "Send agent 1 to warehouse A"
}
```

**Request state:**
```json
{
  "type": "get_state"
}
```

### Server -> Client

**LLM response:**
```json
{
  "type": "llm_response",
  "content": "Routing agent 1 to warehouse A via south corridor.",
  "plan": {
    "tasks": [
      {"agent": "agent_1", "goal": [10, 5], "path": [[0,0], [5,2], [10,5]]}
    ]
  }
}
```

**State update:**
```json
{
  "type": "state_update",
  "agents": {
    "agent_1": {"position": [3, 1.5], "status": "moving", "battery": 95},
    "agent_2": {"position": [5, 0], "status": "idle", "battery": 100}
  }
}
```

**Agent event:**
```json
{
  "type": "agent_event",
  "agent_id": "agent_1",
  "event": "arrived",
  "position": [10, 5]
}
```

**Error:**
```json
{
  "type": "error",
  "content": "Agent 2 is offline, cannot assign task."
}
```

## REST Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Server health check |
| GET | `/state` | Current world state |
| POST | `/command` | Send text command (alternative to WS) |
| GET | `/llm/status` | Check Ollama/OpenAI connection |

### POST /command

```json
// Request
{"content": "List all idle agents"}

// Response
{"response": "Agents idle: agent_3", "plan": null}
```

### GET /state

```json
{
  "agents": {
    "agent_1": {"position": [3, 1], "status": "moving", "battery": 92},
    "agent_2": {"position": [5, 0], "status": "idle", "battery": 100}
  },
  "zones": {
    "warehouse_a": {"x": 10, "y": 5},
    "red_zone": {"x": 7, "y": 3}
  },
  "tasks_in_progress": 1
}
```

## Message Types

| Type | Direction | Fields |
|------|-----------|--------|
| `user_message` | C->S | `content` |
| `get_state` | C->S | - |
| `llm_response` | S->C | `content`, `plan?` |
| `state_update` | S->C | `agents` |
| `agent_event` | S->C | `agent_id`, `event`, `position` |
| `error` | S->C | `content` |
