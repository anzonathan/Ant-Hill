"""Live browser viewer for the sim2d backend: FastAPI + Uvicorn serving the React app.

The frontend lives in `web/` (React + Astryx design system) and is built into
`anthill/web_dist/`. See `anthill.server` for the HTTP/WebSocket API.

Usage:
    viewer = WebViewer(port=8000).start()
    world = viewer.request_world(world)  # optional: edit the map in the browser
    viewer.set_state(build_view_state(world, ants, tasks, paths))
    ...
    viewer.stop()
"""

from __future__ import annotations

import socket
import threading
import time
import webbrowser
from typing import Any

import uvicorn

from anthill.core.ant import Ant
from anthill.core.task import Task
from anthill.server import (
    ChatHandler,
    SimHub,
    build_edit_state,
    create_app,
    parse_world_payload,
)
from anthill.worlds.grid import GridWorld


def build_view_state(
    world: GridWorld,
    ants: list[Ant],
    tasks: list[Task] | None = None,
    paths: dict[str, list[tuple[float, float]]] | None = None,
    step: int = 0,
    sim_time: float = 0.0,
) -> dict[str, Any]:
    """Serialize a world, ants, tasks, and optional planned paths for the viewer."""
    robots = []
    robot_index: dict[str, int] = {}
    for idx, ant in enumerate(ants):
        robot_index[ant.name] = idx
        pose = ant.state.pose
        robots.append(
            {
                "name": ant.name,
                "x": pose.x,
                "y": pose.y,
                "theta": pose.theta,
                "radius": ant.embodiment.footprint_radius,
                "index": idx,
                "task_id": ant.current_task_id,
                "idle": ant.is_idle,
            }
        )
    return {
        "mode": "run",
        "step": step,
        "sim_time": sim_time,
        "width": world.width,
        "height": world.height,
        "circles": [
            {"x": c.x, "y": c.y, "radius": c.radius, "name": c.name}
            for c in world.circles
        ],
        "rects": [
            {
                "x_min": r.x_min,
                "y_min": r.y_min,
                "x_max": r.x_max,
                "y_max": r.y_max,
                "name": r.name,
            }
            for r in world.rects
        ],
        "robots": robots,
        "robot_index": robot_index,
        "tasks": [
            {
                "id": task.id,
                "x": task.goal[0],
                "y": task.goal[1],
                "status": task.status.value,
                "assigned_to": task.assigned_to,
            }
            for task in (tasks or [])
        ],
        "paths": paths or {},
    }


class WebViewer:
    """Runs the FastAPI app on a background Uvicorn thread and exposes live sim state."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8000,
        open_browser: bool = True,
        chat_handler: ChatHandler | None = None,
        llm_model: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.open_browser = open_browser
        self.hub = SimHub(chat_handler=chat_handler, llm_model=llm_model)
        self.app = create_app(self.hub)
        self.url = ""
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def chat_handler(self) -> ChatHandler | None:
        return self.hub.chat_handler

    def start(self, startup_timeout: float = 10.0) -> WebViewer:
        """Bind the port, start Uvicorn in a background thread, and open the browser."""
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        self.port = int(sock.getsockname()[1])

        config = uvicorn.Config(self.app, log_level="warning", lifespan="off")
        server = uvicorn.Server(config)
        self._server = server
        self._thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        self._thread.start()
        deadline = time.monotonic() + startup_timeout
        while not server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError(f"Web viewer failed to start on {self.host}:{self.port}")
            time.sleep(0.01)

        display_host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        if ":" in display_host:
            display_host = f"[{display_host}]"
        self.url = f"http://{display_host}:{self.port}/"
        if self.open_browser:
            webbrowser.open(self.url)
        return self

    def set_state(self, state: dict[str, Any]) -> None:
        """Replace the state pushed to browser clients."""
        self.hub.set_state(state)

    def request_world(self, world: GridWorld, poll_sec: float = 0.25) -> GridWorld:
        """Open the browser map editor on `world` and block until the user starts the run.

        Returns the edited world submitted via `POST /api/world`. Raises
        `KeyboardInterrupt` if interrupted while waiting.
        """
        if self._server is None:
            raise RuntimeError("WebViewer.start() must be called before request_world().")
        self.hub.begin_edit(world)
        return self.hub.wait_for_world(poll_sec)

    def wait(self, timeout: float | None = None) -> None:
        """Block until the server thread stops or `timeout` elapses."""
        if self._thread is not None:
            self._thread.join(timeout)

    def stop(self) -> None:
        """Stop Uvicorn and release the port."""
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        self._server = None

    def hold(self, poll_sec: float = 0.25) -> None:
        """Keep the viewer alive until interrupted (useful after a run finishes)."""
        try:
            while self._thread is not None and self._thread.is_alive():
                time.sleep(poll_sec)
        except KeyboardInterrupt:
            pass

    def __enter__(self) -> WebViewer:
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        del exc_type, exc, tb
        self.stop()


__all__ = [
    "ChatHandler",
    "WebViewer",
    "build_edit_state",
    "build_view_state",
    "parse_world_payload",
]
