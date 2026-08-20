import json
import os
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from ..llm.orchestrator import LLMOrchestrator

llm: LLMOrchestrator = None
connected_clients: list[WebSocket] = []
world_state: dict = {"agents": {}, "zones": {}}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global llm
    provider = os.getenv("LLM_PROVIDER", "ollama")
    model = os.getenv("LLM_MODEL", "granite4b")
    llm = LLMOrchestrator(provider=provider, model=model)
    yield


app = FastAPI(title="Hive Mind API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok", "agents": len(world_state.get("agents", {}))}


@app.get("/llm/status")
async def llm_status():
    provider = os.getenv("LLM_PROVIDER", "ollama")
    model = os.getenv("LLM_MODEL", "granite4b")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    return {
        "provider": provider,
        "model": model,
        "base_url": base_url if provider == "ollama" else None,
    }


@app.get("/state")
async def get_state():
    return world_state


@app.post("/command")
async def post_command(body: dict):
    msg = body.get("content", "")
    result = await llm.interpret(msg, world_state)
    await process_plan(result)
    return result


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    try:
        while True:
            data = await websocket.receive_json()
            await handle_ws_message(websocket, data)
    except WebSocketDisconnect:
        connected_clients.remove(websocket)


async def handle_ws_message(ws: WebSocket, data: dict):
    msg_type = data.get("type")

    if msg_type == "user_message":
        content = data.get("content", "")
        result = await llm.interpret(content, world_state)

        await ws.send_json({
            "type": "llm_response",
            "content": result.get("response", ""),
            "plan": result,
        })
        await process_plan(result)

    elif msg_type == "get_state":
        await ws.send_json({
            "type": "state_update",
            "agents": world_state.get("agents", {}),
        })


async def process_plan(plan: dict):
    tasks = plan.get("tasks", [])
    for task in tasks:
        agent_id = task.get("agent")
        goal = task.get("goal")
        if agent_id and goal:
            await broadcast({
                "type": "agent_command",
                "agent_id": agent_id,
                "goal": goal,
                "constraints": task.get("constraints", []),
            })


async def broadcast(message: dict):
    for client in connected_clients[:]:
        try:
            await client.send_json(message)
        except Exception:
            connected_clients.remove(client)


async def update_world_state(new_state: dict):
    global world_state
    world_state.update(new_state)
    await broadcast({
        "type": "state_update",
        "agents": world_state.get("agents", {}),
    })
