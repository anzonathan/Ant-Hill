"""FastAPI application behind the Anthill web app.

The React frontend lives in `web/` and is built into `anthill/web_dist/`
(`pnpm -C web build`). This module exposes the JSON + WebSocket API it uses:

    GET  /api/health      liveness probe
    GET  /api/state       latest simulation (or map-editor) snapshot
    GET  /api/llm-status  whether LLM chat is configured and reachable
    GET  /api/tasks       every task with its status-change timeline
    GET  /api/tasks/{id}  one task's timeline, planned path, and robot trajectory
    POST /api/chat        {"message": str} -> {"response": str}
    POST /api/chat/stream {"message": str, "history": [...]} -> text/event-stream of
                          reasoning / content / tool events (see anthill.chat)
    POST /api/world       {"world": {...}} submits the map drawn in the editor
    POST /api/session/{action}  mission controls (pause, resume, speed, goto,
                          checkpoint, delete_checkpoint, rename, save, load,
                          new_session, cancel_edit); see anthill.session.MissionRunner
    GET  /api/missions    saved missions in the mission folder
    GET  /api/environments  saved environments (named maps) to start sessions from
    GET  /api/missions/{file}  one saved mission file (download)
    GET  /api/robots      robot addresses known from calibration.json
    POST /api/robots/probe  {"robots": [...]} checks each bridge answers (zero-velocity only)
    WS   /api/ws          pushes every new snapshot as JSON

`SimHub` holds the shared state; it is thread-safe so the simulation loop can run in
the main thread while Uvicorn serves requests from a background thread.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from anthill.control.teleop import keys_to_drive
from anthill.environments import DEFAULT_ENVIRONMENT_DIR, list_environments
from anthill.mission import DEFAULT_MISSION_DIR, list_missions, resolve_mission_file
from anthill.task_history import TaskHistory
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


def build_edit_state(world: GridWorld, cancellable: bool = False) -> dict[str, Any]:
    """Serialize `world` for the browser map editor (no robots, tasks, or paths)."""
    return {
        "mode": "edit",
        "cancellable": cancellable,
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
        # Mission controls (pause, go to step, save, ...) handled by a MissionRunner.
        self._controls: queue.Queue[SimCommand] = queue.Queue()
        self.controls_enabled = False
        # Keyboard teleop: robot -> (last drive args sent to the sim, wall time of the
        # last heartbeat). Only changes become sim commands, so missions stay small.
        self._teleop: dict[str, tuple[dict[str, float], float]] = {}
        self._teleop_lock = threading.Lock()
        self.mission_dir = Path(DEFAULT_MISSION_DIR)
        self.environment_dir = Path(DEFAULT_ENVIRONMENT_DIR)
        self.calibration_file = Path("calibration.json")
        # Set by the run loop; serves per-task replay data.
        self.task_history: TaskHistory | None = None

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

    def begin_edit(self, world: GridWorld, cancellable: bool = False) -> None:
        self._world_ready.clear()
        self._edited_world = None
        self._edit_pending = True
        self.set_state(build_edit_state(world, cancellable=cancellable))

    def end_edit(self) -> None:
        """Close the map editor without a submitted world."""
        self._edit_pending = False
        self._world_ready.clear()
        self._edited_world = None

    def take_world(self) -> GridWorld | None:
        """The submitted world, once (non-blocking); None while the user is still editing."""
        if not self._world_ready.is_set():
            return None
        self._world_ready.clear()
        world, self._edited_world = self._edited_world, None
        return world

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

    def enqueue(self, name: str, args: dict[str, Any]) -> None:
        """Queue a command without waiting for its result (used by the sim loop itself)."""
        self._commands.put(SimCommand(name=name, args=args))

    # -- keyboard teleop -----------------------------------------------------
    TELEOP_TIMEOUT = 0.5  # seconds without a heartbeat before a driven robot is stopped

    def teleop(self, robot: str, keys: list[str]) -> dict[str, Any]:
        """Drive `robot` from the keys the browser reports as held.

        Called on every key change and as a heartbeat (~every 150 ms) while keys are
        held. Repeats only refresh the heartbeat; a change is sent to the sim.
        """
        args = keys_to_drive(keys).as_args()
        now = time.monotonic()
        with self._teleop_lock:
            previous = self._teleop.get(robot)
            if previous is not None and previous[0] == args:
                self._teleop[robot] = (args, now)
                return {"ok": True, "detail": "unchanged", **args}
        result = self.execute("drive_robot", {"robot": robot, **args})
        if result.get("ok"):
            with self._teleop_lock:
                self._teleop[robot] = (args, now)
        return {**result, **args}

    def stale_teleop(self) -> list[str]:
        """Robots still driving whose browser stopped sending heartbeats."""
        now = time.monotonic()
        stale: list[str] = []
        with self._teleop_lock:
            for robot, (args, seen) in list(self._teleop.items()):
                moving = any(v != 0.0 for v in args.values())
                if moving and now - seen > self.TELEOP_TIMEOUT:
                    stale.append(robot)
                    del self._teleop[robot]
        return stale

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
        self.controls_enabled = False
        for command in self.drain_commands() + self.drain_controls():
            command.resolve(False, "The simulation stopped.")

    # -- mission controls ------------------------------------------------------
    def control(self, name: str, args: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        """Queue a mission control for the runner and wait for its result."""
        if not self.controls_enabled:
            return {"ok": False, "detail": "Mission controls are not available yet."}
        command = SimCommand(name=name, args=args)
        self._controls.put(command)
        if not command.done.wait(timeout):
            return {"ok": False, "detail": "The simulation did not respond in time."}
        assert command.result is not None
        return command.result

    def drain_controls(self) -> list[SimCommand]:
        pending: list[SimCommand] = []
        while True:
            try:
                pending.append(self._controls.get_nowait())
            except queue.Empty:
                return pending

    def list_models(self) -> dict[str, Any]:
        """Models the configured provider offers, plus the one in use."""
        lister = getattr(self.chat_handler, "list_models", None)
        if lister is None:
            return {"models": [self.llm_model] if self.llm_model else [], "current": self.llm_model}
        models = lister()
        if self.llm_model and self.llm_model not in models:
            models = [self.llm_model, *models]
        return {"models": models, "current": self.llm_model}

    def set_model(self, model: str) -> None:
        """Switch the chat to `model` for the next message."""
        if self.chat_handler is None or not hasattr(self.chat_handler, "model"):
            raise ValueError("chat is not configured, so the model cannot be changed")
        self.chat_handler.model = model  # type: ignore[attr-defined]
        self.llm_model = model
        self.llm_connected, self.llm_error = False, None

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


class ModelRequest(BaseModel):
    model: str = ""


class RobotUploadRequest(BaseModel):
    name: str = ""
    # [{"name": "robot.urdf", "data": "<base64>"}, ...]; see anthill.robots.save_upload.
    files: list[dict[str, str]] = []


class TeleopRequest(BaseModel):
    robot: str = ""
    keys: list[str] = []


class ProbeRequest(BaseModel):
    robots: list[str] = []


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

    @app.get("/api/llm-models")
    async def llm_models() -> JSONResponse:
        try:
            payload = await run_in_threadpool(hub.list_models)
        except Exception as exc:  # noqa: BLE001 - provider unreachable
            return JSONResponse(
                {"models": [], "current": hub.llm_model, "error": str(exc)},
                status_code=502,
            )
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    @app.post("/api/llm-model")
    def set_llm_model(req: ModelRequest) -> JSONResponse:
        model = req.model.strip()
        if not model:
            return JSONResponse({"response": "model must not be empty"}, status_code=400)
        try:
            hub.set_model(model)
        except ValueError as exc:
            return JSONResponse({"response": str(exc)}, status_code=409)
        return JSONResponse({"response": f"using {model}", "model": model})

    @app.get("/api/robot-models")
    def robot_models() -> JSONResponse:
        from anthill.robots import list_models

        return JSONResponse(
            {"models": [m.to_dict() for m in list_models()]},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/robot-models")
    async def upload_robot_model(req: RobotUploadRequest) -> JSONResponse:
        from anthill.robots import save_upload

        try:
            model = await run_in_threadpool(save_upload, req.name, req.files)
        except ValueError as exc:
            return JSONResponse({"response": str(exc)}, status_code=400)
        return JSONResponse({"response": f"added {model.label}", "model": model.to_dict()})

    @app.get("/api/robots")
    def robots() -> JSONResponse:
        from anthill.backends.real import load_calibration_file

        try:
            known = load_calibration_file(hub.calibration_file)
        except ValueError as exc:
            return JSONResponse({"robots": [], "error": str(exc)})
        return JSONResponse(
            {
                "robots": [
                    {"address": k, "note": str(v.get("note", ""))} for k, v in known.items()
                ],
                "calibration_file": str(hub.calibration_file),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/robots/probe")
    async def probe(req: ProbeRequest) -> JSONResponse:
        from anthill.backends.real import probe_robots

        if not req.robots or len(req.robots) > 32:
            return JSONResponse({"response": "send 1 to 32 robot addresses"}, status_code=400)
        _, state = hub.snapshot()
        live = state.get("links") or {}
        skip = {str(v.get("address")): v for v in live.values() if isinstance(v, dict)}
        try:
            results = await run_in_threadpool(probe_robots, req.robots, skip)
        except ValueError as exc:
            return JSONResponse({"response": str(exc)}, status_code=400)
        return JSONResponse({"robots": results})

    @app.post("/api/teleop")
    def teleop(req: TeleopRequest) -> JSONResponse:
        robot = req.robot.strip()
        if not robot:
            return JSONResponse({"response": "robot must not be empty"}, status_code=400)
        result = hub.teleop(robot, req.keys)
        ok = bool(result.pop("ok", False))
        detail = result.pop("detail", "")
        return JSONResponse({"response": detail, **result}, status_code=200 if ok else 400)

    @app.get("/api/tasks")
    def tasks() -> JSONResponse:
        history = hub.task_history
        items = history.summaries() if history is not None else []
        return JSONResponse({"tasks": items}, headers={"Cache-Control": "no-store"})

    @app.get("/api/tasks/{task_id}")
    def task_detail(task_id: str) -> JSONResponse:
        history = hub.task_history
        record = history.get(task_id) if history is not None else None
        if record is None:
            return JSONResponse({"response": f"unknown task '{task_id}'"}, status_code=404)
        return JSONResponse(record, headers={"Cache-Control": "no-store"})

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

    @app.post("/api/session/{action}")
    async def session_action(action: str, body: dict[str, Any] | None = None) -> JSONResponse:
        result = await run_in_threadpool(hub.control, action, body or {})
        ok = bool(result.pop("ok", False))
        detail = result.pop("detail", "")
        return JSONResponse({"response": detail, **result}, status_code=200 if ok else 400)

    @app.get("/api/missions")
    def missions() -> JSONResponse:
        return JSONResponse(
            {"missions": list_missions(hub.mission_dir), "folder": str(hub.mission_dir)},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/environments")
    def environments() -> JSONResponse:
        return JSONResponse(
            {
                "environments": list_environments(hub.environment_dir),
                "folder": str(hub.environment_dir),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/missions/{file}")
    def mission_file(file: str) -> Any:
        try:
            path = resolve_mission_file(hub.mission_dir, file)
        except ValueError as exc:
            return JSONResponse({"response": str(exc)}, status_code=404)
        return FileResponse(path, media_type="application/json", filename=path.name)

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
