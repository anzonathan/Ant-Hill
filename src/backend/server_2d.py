import asyncio
import json
import math
import random
import os
import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pathlib import Path

app = FastAPI(title="Hive Mind 2D")

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "gemma3:1b")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"status": "ok", "message": "Hive Mind API running. Open http://localhost:3000 for UI."}


# ─── WORLD STATE ────────────────────────────────────────────────────────────────

GRID_SIZE = 25

agents = {}
zones = {
    "warehouse_a":  {"x": 5,  "y": 5,  "color": "#4caf50", "label": "Warehouse A"},
    "warehouse_b":  {"x": 20, "y": 5,  "color": "#4caf50", "label": "Warehouse B"},
    "warehouse_c":  {"x": 12, "y": 20, "color": "#4caf50", "label": "Warehouse C"},
    "red_zone":     {"x": 10, "y": 10, "color": "#f44336", "no_go": True, "label": "Hazard Zone"},
    "charging":     {"x": 0,  "y": 24, "color": "#2196f3", "label": "Charging Station"},
    "depot":        {"x": 24, "y": 24, "color": "#ff9800", "label": "Depot"},
    "loading_dock": {"x": 12, "y": 2,  "color": "#9c27b0", "label": "Loading Dock"},
    "gate_north":   {"x": 12, "y": 0,  "color": "#00bcd4", "label": "Gate North"},
    "gate_south":   {"x": 12, "y": 24, "color": "#00bcd4", "label": "Gate South"},
}

obstacles = [
    # Wall segments
    *[{"x": 3, "y": i} for i in range(4, 14)],
    *[{"x": 8, "y": i} for i in range(6, 16)],
    *[{"x": 15, "y": i} for i in range(4, 14)],
    *[{"x": 20, "y": i} for i in range(8, 18)],
    # Pillars
    {"x": 6, "y": 8}, {"x": 6, "y": 12},
    {"x": 18, "y": 8}, {"x": 18, "y": 12},
    # Crates
    *[{"x": i, "y": 18} for i in range(2, 6)],
    *[{"x": i, "y": 22} for i in range(18, 23)],
]

connected_clients = []
chat_history = []

AGENT_COLORS = ["#f44336", "#2196f3", "#ff9800", "#9c27b0", "#00bcd4", "#ff5722"]

for i in range(1, 7):
    agents[f"agent_{i}"] = {
        "id": f"agent_{i}",
        "x": random.randint(0, 4),
        "y": random.randint(20, 24),
        "goal_x": None,
        "goal_y": None,
        "goal_name": None,
        "path": [],
        "status": "idle",
        "battery": 100,
        "speed": 0.4 + random.random() * 0.2,
        "color": AGENT_COLORS[i - 1],
        "type": random.choice(["rover", "drone"]),
    }


# ─── A* PATHFINDING ─────────────────────────────────────────────────────────────

def astar(start, goal, grid_size, obstacles_list):
    sx, sy = start
    gx, gy = goal
    if not (0 <= sx < grid_size and 0 <= sy < grid_size):
        return []
    if not (0 <= gx < grid_size and 0 <= gy < grid_size):
        return []

    obstacle_set = {(o["x"], o["y"]) for o in obstacles_list}
    nogo_set = {(z["x"], z["y"]) for z in zones.values() if z.get("no_go")}

    open_set = {(sx, sy)}
    came_from = {}
    g_score = {(sx, sy): 0}

    while open_set:
        current = min(open_set, key=lambda p: g_score.get(p, float("inf")) + abs(p[0]-gx) + abs(p[1]-gy))
        cx, cy = current

        if current == (gx, gy):
            path = []
            while current in came_from:
                path.append(list(current))
                current = came_from[current]
            path.append([sx, sy])
            return path[::-1]

        open_set.remove(current)
        for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < grid_size and 0 <= ny < grid_size:
                if (nx, ny) not in obstacle_set and (nx, ny) not in nogo_set:
                    new_g = g_score[current] + 1
                    if new_g < g_score.get((nx, ny), float("inf")):
                        g_score[(nx, ny)] = new_g
                        came_from[(nx, ny)] = current
                        open_set.add((nx, ny))

    return []


def find_nearest_idle_agent(goal_x, goal_y):
    best = None
    best_dist = float("inf")
    for aid, agent in agents.items():
        if agent["status"] == "idle":
            d = abs(agent["x"] - goal_x) + abs(agent["y"] - goal_y)
            if d < best_dist:
                best_dist = d
                best = aid
    return best


# ─── LLM INTEGRATION ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are the Hive Mind orchestrator. Users speak naturally. You decode intent into agent actions.

AGENTS: agent_1 through agent_6 (some idle, some moving)
ZONES: warehouse_a, warehouse_b, warehouse_c, red_zone (DANGER), charging, depot, loading_dock, gate_north, gate_south

OUTPUT FORMAT (JSON only, no markdown):
{
  "thinking": "Your step-by-step reasoning about what the user wants and why you chose each agent",
  "response": "short tactical reply",
  "tasks": [{"agent": "agent_X", "goal": "zone_name", "reason": "why this agent"}]
}

Show your chain of thought in "thinking". Explain:
1. What you think the user wants
2. Which agents are available and their positions
3. Why you picked each agent (closest, battery, etc.)
4. Any constraints or risks

INTERPRET ANYTHING:
- "go there" / "move it" / "dispatch" -> pick best idle agent, send to most logical zone
- "bring everything to X" / "load up X" -> all idle agents to that zone
- "retreat" / "fall back" / "come home" -> all to charging
- "explore" / "scout" / "patrol" -> spread agents across warehouses
- "hurry" / "fast" / "rush" -> same but reply urgency
- "agent X is tired" / "battery low" -> that agent to charging
- "block the gate" / "guard X" -> send nearest idle to that zone
- "formations" / "surround X" -> multiple agents to different positions around target
- "what's up" / "status" / "report" -> no tasks, just report state
- "stop" / "halt" / "cancel" -> return {"response":"stopping","tasks":[],"stop_all":true}
- Coordinates like "(5,10)" or "position 5 10" -> use as goal directly
- Any destination word -> map to closest zone or use coordinates

NEVER refuse. Always find something useful. If ambiguous, pick the most likely intent."""


async def call_llm(user_message: str, world_state: dict) -> dict:
    context = f"Current world state:\n{json.dumps(world_state, indent=2)}\n\nUser command: {user_message}"

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": context},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.3, "num_predict": 150, "num_ctx": 512},
                },
                timeout=45.0,
            )
            data = resp.json()
            content = data["message"]["content"]

            # Extract JSON from response
            json_start = content.find("{")
            json_end = content.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                return json.loads(content[json_start:json_end])
            else:
                return {"response": content, "tasks": []}

    except Exception as e:
        # Fallback: local parser
        return fallback_parse(user_message)


def fallback_parse(message: str) -> dict:
    msg = message.lower()
    tasks = []

    # Stop command
    if any(w in msg for w in ["stop", "halt", "cancel", "freeze"]):
        for aid in agents:
            agents[aid]["goal_x"] = None
            agents[aid]["goal_y"] = None
            agents[aid]["goal_name"] = None
            agents[aid]["path"] = []
            agents[aid]["status"] = "idle"
        return {"response": "All agents stopped.", "tasks": [], "stop_all": True}

    # Status
    if any(w in msg for w in ["status", "report", "check", "how many"]):
        idle = [a for a in agents.values() if a["status"] == "idle"]
        moving = [a for a in agents.values() if a["status"] == "moving"]
        return {"response": f"Idle: {len(idle)}, Moving: {len(moving)}", "tasks": []}

    # Find zone mention
    found_zone = None
    for zone_name in zones:
        if zone_name.replace("_", " ") in msg or zone_name in msg:
            found_zone = zone_name
            break

    # Quick mappings
    zone_aliases = {
        "home": "charging", "base": "charging", "charge": "charging",
        "warehouse": "warehouse_a", "store": "warehouse_a",
        "dock": "loading_dock", "loading": "loading_dock",
        "gate": "gate_north", "exit": "gate_south",
    }
    if not found_zone:
        for alias, zone in zone_aliases.items():
            if alias in msg:
                found_zone = zone
                break

    if found_zone and not zones[found_zone].get("no_go"):
        # Find agents
        agent_ids = []
        if "all" in msg or "everyone" in msg:
            agent_ids = [aid for aid, a in agents.items() if a["status"] == "idle"]
        else:
            for i in range(1, 7):
                if f"agent {i}" in msg or f"agent_{i}" in msg:
                    if agents[f"agent_{i}"]["status"] == "idle":
                        agent_ids.append(f"agent_{i}")
            if not agent_ids:
                agent_ids = [find_nearest_idle_agent(zones[found_zone]["x"], zones[found_zone]["y"])]
                agent_ids = [a for a in agent_ids if a]

        for aid in agent_ids:
            zone = zones[found_zone]
            agent = agents[aid]
            path = astar(
                (int(agent["x"]), int(agent["y"])),
                (zone["x"], zone["y"]),
                GRID_SIZE,
                obstacles,
            )
            if path:
                agent["goal_x"] = zone["x"]
                agent["goal_y"] = zone["y"]
                agent["goal_name"] = found_zone
                agent["path"] = path
                agent["status"] = "moving"
                tasks.append({"agent": aid, "goal": found_zone, "status": "dispatched"})

        if tasks:
            return {"response": f"Sending {len(tasks)} agent(s) to {found_zone}", "tasks": tasks}

    return {"response": f"Try: 'send all to warehouse', 'agent 1 go to charging', 'stop'", "tasks": []}


# ─── QUICK LOCAL PARSER (instant, no LLM) ───────────────────────────────────────

ZONE_ALIASES = {
    "home": "charging", "base": "charging", "charge": "charging", "charging station": "charging",
    "warehouse": "warehouse_a", "store": "warehouse_a", "depot": "depot",
    "dock": "loading_dock", "loading": "loading_dock", "loading dock": "loading_dock",
    "gate": "gate_north", "exit": "gate_south", "north gate": "gate_north", "south gate": "gate_south",
    "hazard": "red_zone", "danger": "red_zone", "red": "red_zone",
}

def quick_parse(message: str):
    msg = message.lower().strip()

    # Stop
    if msg in ["stop", "halt", "cancel", "freeze", "stop all", "all stop"]:
        for aid in agents:
            agents[aid]["goal_x"] = None
            agents[aid]["goal_y"] = None
            agents[aid]["goal_name"] = None
            agents[aid]["path"] = []
            agents[aid]["status"] = "idle"
        return {"response": "All agents stopped.", "thinking": "Local: instant stop command.", "tasks": [], "executed": [], "stop_all": True}

    # Status
    if msg in ["status", "report", "how many", "what's up", "whats up", "check"]:
        idle = [a for a in agents.values() if a["status"] == "idle"]
        moving = [a for a in agents.values() if a["status"] == "moving"]
        return {"response": f"Idle: {len(idle)}, Moving: {len(moving)}", "thinking": "Local: status check.", "tasks": [], "executed": []}

    # Find zone
    found_zone = None
    for zone_name in zones:
        if zone_name.replace("_", " ") in msg or zone_name in msg:
            found_zone = zone_name
            break
    if not found_zone:
        for alias, zone in ZONE_ALIASES.items():
            if alias in msg:
                found_zone = zone
                break

    if not found_zone:
        return None

    if zones.get(found_zone, {}).get("no_go"):
        return {"response": f"Cannot send to {found_zone} - hazard zone!", "thinking": "Local: blocked no-go zone.", "tasks": [], "executed": []}

    # Find agents
    agent_ids = []
    if "all" in msg or "everyone" in msg or "every" in msg:
        agent_ids = [aid for aid, a in agents.items() if a["status"] == "idle"]
    else:
        for i in range(1, 7):
            if f"agent {i}" in msg or f"agent_{i}" in msg or f"agent{i}" in msg:
                if agents.get(f"agent_{i}", {}).get("status") == "idle":
                    agent_ids.append(f"agent_{i}")
        if not agent_ids:
            nid = find_nearest_idle_agent(zones[found_zone]["x"], zones[found_zone]["y"])
            if nid:
                agent_ids = [nid]

    if not agent_ids:
        return {"response": f"No idle agents for {found_zone}", "thinking": "Local: all agents busy.", "tasks": [], "executed": []}

    executed = []
    for aid in agent_ids:
        zone = zones[found_zone]
        agent = agents[aid]
        path = astar((int(agent["x"]), int(agent["y"])), (zone["x"], zone["y"]), GRID_SIZE, obstacles)
        if path:
            agent["goal_x"] = zone["x"]
            agent["goal_y"] = zone["y"]
            agent["goal_name"] = found_zone
            agent["path"] = path
            agent["status"] = "moving"
            executed.append({"agent": aid, "goal": found_zone, "status": "dispatched"})

    if executed:
        return {
            "response": f"Sending {len(executed)} agent(s) to {found_zone}",
            "thinking": f"Local quick-parse: matched zone '{found_zone}', assigned {len(executed)} idle agents.",
            "tasks": executed,
            "executed": executed,
        }

    return None


# ─── COMMAND PROCESSING ─────────────────────────────────────────────────────────

async def process_command(message: str) -> dict:
    # Instant local parse for common commands (no LLM latency)
    quick = quick_parse(message)
    if quick:
        return quick

    world_state = {
        "agents": {aid: {k: v for k, v in a.items() if k != "path"} for aid, a in agents.items()},
        "zones": {k: v for k, v in zones.items()},
    }

    result = await call_llm(message, world_state)

    # Handle stop
    if result.get("stop_all"):
        for aid in agents:
            agents[aid]["goal_x"] = None
            agents[aid]["goal_y"] = None
            agents[aid]["goal_name"] = None
            agents[aid]["path"] = []
            agents[aid]["status"] = "idle"
        return {"response": "All agents stopped.", "executed": []}

    tasks = result.get("tasks", [])
    executed = []

    for task in tasks:
        aid = task.get("agent") or task.get("agent_id") or task.get("id")
        goal = task.get("goal") or task.get("destination") or task.get("target") or task.get("zone")

        if not aid or aid not in agents:
            continue

        # Fuzzy match zone name
        matched_zone = None
        if goal:
            gl = goal.lower().strip()
            for zname in zones:
                if gl == zname or gl == zname.replace("_", " ") or zname in gl or gl in zname:
                    matched_zone = zname
                    break
            if not matched_zone:
                for alias, zname in ZONE_ALIASES.items():
                    if alias in gl:
                        matched_zone = zname
                        break

        # Handle direct coordinates
        if goal and goal.startswith("[") and not matched_zone:
            try:
                coords = json.loads(goal)
                gx, gy = int(coords[0]), int(coords[1])
                goal_name = f"[{gx},{gy}]"
            except:
                continue
        elif matched_zone:
            zone = zones[matched_zone]
            gx, gy = zone["x"], zone["y"]
            goal_name = matched_zone
            if zone.get("no_go"):
                executed.append({"agent": aid, "goal": matched_zone, "status": "rejected_no_go"})
                continue
        else:
            continue

        agent = agents[aid]
        path = astar(
            (int(agent["x"]), int(agent["y"])),
            (gx, gy),
            GRID_SIZE,
            obstacles,
        )

        if path:
            agent["goal_x"] = gx
            agent["goal_y"] = gy
            agent["goal_name"] = goal_name
            agent["path"] = path
            agent["status"] = "moving"
            executed.append({"agent": aid, "goal": goal_name, "status": "dispatched"})
        else:
            executed.append({"agent": aid, "goal": goal_name, "status": "no_path"})

    result["executed"] = executed
    return result


# ─── API ENDPOINTS ───────────────────────────────────────────────────────────────

@app.get("/state")
async def get_state():
    return {
        "agents": agents,
        "zones": zones,
        "obstacles": obstacles,
        "grid_size": GRID_SIZE,
    }


@app.get("/llm/status")
async def llm_status():
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags", timeout=5.0)
            models = [m["name"] for m in resp.json().get("models", [])]
            return {"status": "ok", "model": LLM_MODEL, "available": models}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    try:
        await websocket.send_json({
            "type": "state_update",
            "agents": agents,
            "zones": zones,
            "obstacles": obstacles,
        })

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "user_message":
                content = data.get("content", "")
                result = await process_command(content)

                await websocket.send_json({
                    "type": "llm_response",
                    "content": result.get("response", ""),
                    "thinking": result.get("thinking", ""),
                    "tasks": result.get("executed", []),
                })

            elif msg_type == "get_state":
                await websocket.send_json({
                    "type": "state_update",
                    "agents": agents,
                    "zones": zones,
                    "obstacles": obstacles,
                })

    except WebSocketDisconnect:
        connected_clients.remove(websocket)


# ─── SIMULATION LOOP ────────────────────────────────────────────────────────────

async def simulation_loop():
    while True:
        for aid, agent in agents.items():
            if agent["status"] == "moving" and agent["path"]:
                next_pos = agent["path"][0]
                dx = next_pos[0] - agent["x"]
                dy = next_pos[1] - agent["y"]
                dist = math.sqrt(dx**2 + dy**2)

                if dist < 0.3:
                    agent["path"].pop(0)
                    if not agent["path"]:
                        agent["status"] = "arrived"
                        agent["goal_x"] = None
                        agent["goal_y"] = None
                        # Auto idle after arrival
                        asyncio.create_task(delayed_idle(aid))
                else:
                    agent["x"] += (dx / dist) * agent["speed"]
                    agent["y"] += (dy / dist) * agent["speed"]

            # Drain battery
            if agent["status"] == "moving":
                agent["battery"] = max(0, agent["battery"] - 0.02)

        # Broadcast
        for client in connected_clients[:]:
            try:
                await client.send_json({
                    "type": "state_update",
                    "agents": agents,
                    "zones": zones,
                    "obstacles": obstacles,
                })
            except Exception:
                connected_clients.remove(client)

        await asyncio.sleep(0.1)


async def delayed_idle(aid):
    await asyncio.sleep(1.0)
    if aid in agents and agents[aid]["status"] == "arrived":
        agents[aid]["status"] = "idle"


@app.on_event("startup")
async def startup():
    asyncio.create_task(simulation_loop())
