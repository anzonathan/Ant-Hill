"""FastAPI application behind the Anthill web app.

The React frontend lives in `web/` and is built into `anthill/web_dist/`
(`pnpm -C web build`). This module exposes the JSON + WebSocket API it uses:

    GET  /api/health      liveness probe
    GET  /api/state       latest simulation (or map-editor) snapshot
    GET  /api/llm-status  whether LLM chat is configured and reachable
    POST /api/chat        {"message": str} -> {"response": str}
    POST /api/chat/stream {"message": str, "history": [...]} -> text/event-stream of
                          reasoning / content / tool events (see anthill.chat)
    POST /api/world       {"world": {...}} submits the map drawn in the editor
    WS   /api/ws          pushes every new snapshot as JSON

`SimHub` holds the shared state; it is thread-safe so the simulation loop can run in
the main thread while Uvicorn serves requests from a background thread.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from anthill.worlds.builder import world_from_dict, world_to_dict
from anthill.worlds.grid import GridWorld, RectObstacle

ChatHandler = Callable[[str, dict[str, Any]], Any]

WEB_DIST = Path(__file__).with_name("web_dist")

_MISSING_BUILD_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anthill</title></head>
<body style="font-family: system-ui, sans-serif; padding: 2rem">
<h1>Anthill API is running</h1>
<p>The web app has not been built yet. Run:</p>
<pre>pnpm -C web install
pnpm -C web build</pre>
<p>or start the dev server with <code>pnpm -C web dev</code>.</p>
<p>API: <a href="/api/state">/api/state</a></p>
</body></html>
"""


def build_edit_state(world: GridWorld) -> dict[str, Any]:
    """Serialize `world` for the browser map editor (no robots, tasks, or paths)."""
    return {
        "mode": "edit",
        "step": 0,
        "sim_time": 0.0,
        **world_to_dict(world),
        "robots": [],
        "robot_index": {},
        "tasks": [],
        "paths": {},
    }


def parse_world_payload(data: Any) -> GridWorld:
    """Validate a browser-submitted world dict and return a `GridWorld`.

    Obstacles are clipped to the world bounds; degenerate shapes are dropped.
    Raises `ValueError` on malformed input.
    """
    if not isinstance(data, dict):
        raise ValueError("world must be a JSON object")
    try:
        world = world_from_dict(
            {
                "width": data["width"],
                "height": data["height"],
                "resolution": data.get("resolution", 0.25),
                "circles": [
                    {**c, "name": c.get("name") or f"circle_{i}"}
                    for i, c in enumerate(data.get("circles", []))
                ],
                "rects": [
                    {**r, "name": r.get("name") or f"wall_{i}"}
                    for i, r in enumerate(data.get("rects", []))
                ],
            }
        )
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError(f"malformed world: {exc}") from exc
    if world.width <= 0.0 or world.height <= 0.0 or world.resolution <= 0.0:
        raise ValueError("width, height, and resolution must be positive")
    world.circles = [c for c in world.circles if c.radius > 0.0]
    clipped = [
        RectObstacle(
            x_min=max(0.0, min(r.x_min, r.x_max)),
            y_min=max(0.0, min(r.y_min, r.y_max)),
            x_max=min(world.width, max(r.x_min, r.x_max)),
            y_max=min(world.height, max(r.y_min, r.y_max)),
            name=r.name,
        )
        for r in world.rects
    ]
    world.rects = [r for r in clipped if r.x_max > r.x_min and r.y_max > r.y_min]
    return world


@dataclass
class SimCommand:
    """A chat tool call waiting to be applied by the simulation loop."""

    name: str
    args: dict[str, Any]
    result: dict[str, Any] | None = None
    done: threading.Event = field(default_factory=threading.Event)

    def resolve(self, ok: bool, detail: str, **meta: Any) -> None:
        """Finish the command; `meta` (e.g. task_id, agent_ids) is passed to the call log."""
        self.result = {"ok": ok, "detail": detail, **meta}
        self.done.set()


class SimHub:
    """Thread-safe shared state between the simulation loop and the web server."""

    def __init__(
        self,
        chat_handler: ChatHandler | None = None,
        llm_model: str | None = None,
    ) -> None:
        self.chat_handler = chat_handler
        self.llm_model = llm_model
        self.llm_connected = False
        self.llm_error: str | None = None
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {}
        self._version = 0
        self._edit_pending = False
        self._edited_world: GridWorld | None = None
        self._world_ready = threading.Event()
        self._commands: queue.Queue[SimCommand] = queue.Queue()
        self.accepting_commands = False

    # -- state ---------------------------------------------------------------
    def set_state(self, state: dict[str, Any]) -> None:
        with self._lock:
            self._state = state
            self._version += 1

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            return self._version, self._state

    # -- map editor ----------------------------------------------------------
    @property
    def edit_pending(self) -> bool:
        return self._edit_pending

    def begin_edit(self, world: GridWorld) -> None:
        self._world_ready.clear()
        self._edited_world = None
        self._edit_pending = True
        self.set_state(build_edit_state(world))

    def submit_world(self, world: GridWorld) -> None:
        self._edited_world = world
        self._edit_pending = False
        self._world_ready.set()

    def wait_for_world(self, poll_sec: float = 0.25) -> GridWorld:
        try:
            while not self._world_ready.wait(poll_sec):
                pass
        finally:
            self._edit_pending = False
        assert self._edited_world is not None
        return self._edited_world

    # -- chat commands -------------------------------------------------------
    def execute(self, name: str, args: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
        """Queue a tool call for the simulation loop and wait for its result."""
        if not self.accepting_commands:
            return {
                "ok": False,
                "detail": "The simulation is not running (still in the map editor or stopped).",
            }
        command = SimCommand(name=name, args=args)
        self._commands.put(command)
        if not command.done.wait(timeout):
            return {"ok": False, "detail": "The simulation did not respond in time."}
        assert command.result is not None
        return command.result

    def drain_commands(self) -> list[SimCommand]:
        """Take every queued command (called from the simulation loop)."""
        pending: list[SimCommand] = []
        while True:
            try:
                pending.append(self._commands.get_nowait())
            except queue.Empty:
                return pending

    def stop_accepting(self) -> None:
        """Stop taking commands and fail any still queued."""
        self.accepting_commands = False
        for command in self.drain_commands():
            command.resolve(False, "The simulation stopped.")

    def llm_status(self) -> dict[str, Any]:
        return {
            "enabled": self.chat_handler is not None,
            "connected": self.llm_connected,
            "model": self.llm_model,
            "error": self.llm_error,
        }


class ChatRequest(BaseModel):
    message: str = ""
    history: list[dict[str, str]] = []


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event)}\n\n"


class WorldRequest(BaseModel):
    world: dict[str, Any] | None = None


def create_app(hub: SimHub, web_dist: Path | None = None) -> FastAPI:
    """Build the FastAPI app serving the API and the built React frontend."""
    dist = web_dist if web_dist is not None else WEB_DIST
    app = FastAPI(title="Anthill", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/state")
    def state() -> JSONResponse:
        _, snap = hub.snapshot()
        return JSONResponse(snap, headers={"Cache-Control": "no-store"})

    @app.get("/api/llm-status")
    def llm_status() -> JSONResponse:
        return JSONResponse(hub.llm_status(), headers={"Cache-Control": "no-store"})

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> JSONResponse:
        message = req.message.strip()
        if not message:
            return JSONResponse({"response": "message must not be empty"}, status_code=400)
        if hub.chat_handler is None:
            return JSONResponse(
                {
                    "response": (
                        "Chat is not configured. Restart with "
                        "`anthill run --web --llm` to test an LLM."
                    )
                },
                status_code=503,
            )
        _, snap = hub.snapshot()
        handler = hub.chat_handler
        try:
            result = await run_in_threadpool(handler, message, dict(snap))
            hub.llm_connected = True
            hub.llm_error = None
        except Exception as exc:  # noqa: BLE001 - surface provider errors to UI
            hub.llm_connected = False
            hub.llm_error = str(exc)
            return JSONResponse({"response": f"LLM error: {exc}"}, status_code=502)
        payload = result if isinstance(result, dict) else {"response": str(result)}
        return JSONResponse(payload)

    @app.post("/api/chat/stream")
    def chat_stream(req: ChatRequest) -> Any:
        message = req.message.strip()
        if not message:
            return JSONResponse({"response": "message must not be empty"}, status_code=400)
        handler = hub.chat_handler
        if handler is None:
            return JSONResponse(
                {
                    "response": (
                        "Chat is not configured. Restart with "
                        "`anthill run --web --llm` to test an LLM."
                    )
                },
                status_code=503,
            )
        _, snap = hub.snapshot()
        snap = dict(snap)

        def events() -> Iterator[str]:
            stream = getattr(handler, "stream", None)
            if stream is None:
                # Plain callable handler: one content event with the whole reply.
                try:
                    reply = handler(message, snap)
                    yield _sse({"type": "content", "delta": str(reply)})
                    hub.llm_connected, hub.llm_error = True, None
                except Exception as exc:  # noqa: BLE001 - surface provider errors to UI
                    hub.llm_connected, hub.llm_error = False, str(exc)
                    yield _sse({"type": "error", "message": f"LLM error: {exc}"})
                yield _sse({"type": "done"})
                return
            failed = False
            for event in stream(message, snap, history=req.history, execute=hub.execute):
                if event.get("type") == "error":
                    failed = True
                    hub.llm_connected, hub.llm_error = False, str(event.get("message"))
                yield _sse(event)
            if not failed:
                hub.llm_connected, hub.llm_error = True, None

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/world")
    def submit_world(req: WorldRequest) -> JSONResponse:
        if not hub.edit_pending:
            return JSONResponse({"response": "map editing is not active"}, status_code=409)
        try:
            world = parse_world_payload(req.world)
        except ValueError as exc:
            return JSONResponse({"response": str(exc)}, status_code=400)
        hub.submit_world(world)
        return JSONResponse(
            {"response": "map accepted", "circles": len(world.circles), "rects": len(world.rects)}
        )

    @app.websocket("/api/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        last = -1
        try:
            while True:
                version, snap = hub.snapshot()
                if version != last:
                    await socket.send_text(json.dumps(snap))
                    last = version
                await asyncio.sleep(0.02)
        except (WebSocketDisconnect, RuntimeError):
            return

    index = dist / "index.html"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def root() -> Any:
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-store"})
        return HTMLResponse(_MISSING_BUILD_HTML)

    @app.get("/{name}", include_in_schema=False)
    def top_level_file(name: str) -> Any:
        # Files Vite copies from web/public (favicon etc.). Anything else falls back
        # to the SPA entry so client-side routes keep working.
        candidate = (dist / name).resolve()
        if candidate.parent == dist.resolve() and candidate.is_file():
            return FileResponse(candidate)
        return root()

    return app


__all__ = [
    "ChatHandler",
    "SimCommand",
    "SimHub",
    "WEB_DIST",
    "build_edit_state",
    "create_app",
    "parse_world_payload",
]
