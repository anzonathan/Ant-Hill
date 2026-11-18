"""Live browser viewer for the pure-NumPy sim2d backend.

No FastAPI or Uvicorn dependency: the viewer uses only the Python standard library
HTTP server and serves a self-contained canvas UI on a local port.

Usage:
    viewer = WebViewer(port=8000).start()
    viewer.set_state(build_view_state(world, backend, ants, tasks, paths))
    ...
    viewer.stop()
"""

from __future__ import annotations

import json
import threading
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from anthill.core.ant import Ant
from anthill.core.task import Task
from anthill.worlds.grid import GridWorld

ChatHandler = Callable[[str, dict[str, Any]], Any]

_ROBOT_COLORS = (
    "#00e5ff",
    "#ff5a00",
    "#2ecc71",
    "#f1c40f",
    "#9b59b6",
    "#e74c3c",
    "#1abc9c",
    "#fd79a8",
)

def _load_html() -> str:
    """Load the self-contained web UI shipped beside this module."""
    return Path(__file__).with_name("webui.html").read_text(encoding="utf-8")


HTML_PAGE = _load_html()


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
    """Threaded local HTTP viewer for live sim2d state."""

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
        self.chat_handler = chat_handler
        self.llm_model = llm_model
        self.llm_connected = False
        self.llm_error: str | None = None
        self.url = ""
        self._state: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> WebViewer:
        """Start the HTTP server in a background thread and open the browser."""
        viewer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                if self.path in ("/", "/index.html"):
                    body = HTML_PAGE.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == "/state":
                    with viewer._lock:
                        payload = json.dumps(viewer._state).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if self.path == "/health":
                    body = b'{"status":"ok"}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == "/llm-status":
                    status = {
                        "enabled": viewer.chat_handler is not None,
                        "connected": viewer.llm_connected,
                        "model": viewer.llm_model,
                        "error": viewer.llm_error,
                    }
                    body = json.dumps(status).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)

            def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
                if self.path != "/chat":
                    self.send_error(404)
                    return
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(length)
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"response": "invalid JSON request"})
                    return
                message = str(data.get("message", "")).strip()
                if not message:
                    self._send_json(400, {"response": "message must not be empty"})
                    return
                with viewer._lock:
                    state = dict(viewer._state)
                if viewer.chat_handler is None:
                    self._send_json(
                        503,
                        {
                            "response": (
                                "Chat is not configured. Restart with "
                                "`anthill run --web --llm` to test an LLM."
                            )
                        },
                    )
                    return
                try:
                    result = viewer.chat_handler(message, state)
                    viewer.llm_connected = True
                    viewer.llm_error = None
                except Exception as exc:  # noqa: BLE001 - surface provider errors to UI
                    viewer.llm_connected = False
                    viewer.llm_error = str(exc)
                    self._send_json(502, {"response": f"LLM error: {exc}"})
                    return
                payload = result if isinstance(result, dict) else {"response": str(result)}
                self._send_json(200, payload)

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                del format, args

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        display_host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        self.url = f"http://{display_host}:{self.port}/"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        if self.open_browser:
            webbrowser.open(self.url)
        return self

    def set_state(self, state: dict[str, Any]) -> None:
        """Replace the state served to browser clients."""
        with self._lock:
            self._state = state

    def wait(self, timeout: float | None = None) -> None:
        """Block until the server thread stops or `timeout` elapses."""
        if self._thread is not None:
            self._thread.join(timeout)

    def stop(self) -> None:
        """Stop the HTTP server and release the port."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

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


__all__ = ["ChatHandler", "HTML_PAGE", "WebViewer", "build_view_state"]
