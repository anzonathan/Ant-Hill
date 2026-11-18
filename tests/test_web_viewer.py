"""Tests for the local browser viewer used by `anthill run --web`."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from anthill import Ant, AntState, Pose, Task
from anthill.core.task import TaskStatus
from anthill.embodiments import make_kiwi_robot
from anthill.run import RunConfig, run_swarm
from anthill.viewer import WebViewer, build_view_state
from anthill.worlds.builder import make_empty_world
from anthill.worlds.grid import CircleObstacle, GridWorld


def test_web_viewer_serves_html_and_state() -> None:
    world = make_empty_world(8.0, 6.0)
    embodiment = make_kiwi_robot()
    ant = Ant(
        name="ant_0",
        embodiment=embodiment,
        state=AntState(name="ant_0", pose=Pose(1.0, 2.0, 0.25)),
    )
    tasks = [Task(id="t0", goal=(4.0, 4.0), status=TaskStatus.IN_PROGRESS)]
    state = build_view_state(world, [ant], tasks, {"ant_0": [(1.0, 2.0), (4.0, 4.0)]})

    viewer = WebViewer(port=0, open_browser=False)
    try:
        viewer.start()
        viewer.set_state(state)

        with urllib.request.urlopen(viewer.url, timeout=2.0) as response:
            html = response.read().decode("utf-8")
        # Either the built React app or the "not built yet" fallback page.
        assert "Anthill" in html or 'id="root"' in html

        with urllib.request.urlopen(viewer.url + "api/state", timeout=2.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["width"] == 8.0
        assert payload["robots"][0]["name"] == "ant_0"
        assert payload["tasks"][0]["id"] == "t0"
        assert payload["paths"]["ant_0"][-1] == [4.0, 4.0]
    finally:
        viewer.stop()


def test_run_swarm_web_mode_starts_and_stops_viewer() -> None:
    cfg = RunConfig(
        agents=1,
        width=8.0,
        height=6.0,
        steps=20,
        seed=3,
        web=True,
        web_port=0,
        open_browser=False,
        web_hold=False,
    )
    summary = run_swarm(cfg)
    assert summary["agents"] == 1
    assert summary["viewer_url"] is not None
    assert summary["viewer_url"].startswith("http://127.0.0.1:")


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_web_map_editor_round_trip() -> None:
    viewer = WebViewer(port=0, open_browser=False).start()
    try:
        # Not in edit mode yet: the server rejects map submissions.
        status, _ = _post_json(viewer.url + "api/world", {"world": {"width": 4, "height": 3}})
        assert status == 409

        result: dict = {}
        thread = threading.Thread(
            target=lambda: result.setdefault(
                "world", viewer.request_world(make_empty_world(8.0, 6.0))
            ),
            daemon=True,
        )
        thread.start()
        deadline = time.time() + 2.0
        while time.time() < deadline:
            with urllib.request.urlopen(viewer.url + "api/state", timeout=2.0) as response:
                if json.loads(response.read().decode("utf-8")).get("mode") == "edit":
                    break
            time.sleep(0.02)

        status, body = _post_json(viewer.url + "api/world", {"world": {"width": "x"}})
        assert status == 400

        world_payload = {
            "width": 8.0,
            "height": 6.0,
            "resolution": 0.25,
            "circles": [{"x": 2.0, "y": 2.0, "radius": 0.4}],
            # Out-of-bounds wall gets clipped; zero-area wall gets dropped.
            "rects": [
                {"x_min": 5.0, "y_min": -1.0, "x_max": 5.5, "y_max": 9.0, "name": "w"},
                {"x_min": 1.0, "y_min": 1.0, "x_max": 1.0, "y_max": 2.0},
            ],
        }
        status, body = _post_json(viewer.url + "api/world", {"world": world_payload})
        assert status == 200
        assert body["circles"] == 1 and body["rects"] == 1
        thread.join(timeout=2.0)
        world = result["world"]
        assert world.circles[0].name == "circle_0"
        assert (world.rects[0].y_min, world.rects[0].y_max) == (0.0, 6.0)
    finally:
        viewer.stop()


def test_run_swarm_draw_uses_world_from_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def fake_request(self: WebViewer, world: GridWorld) -> GridWorld:
        seen["url"] = self.url
        world.circles.append(CircleObstacle(x=4.0, y=3.0, radius=0.5, name="drawn"))
        return world

    monkeypatch.setattr(WebViewer, "request_world", fake_request)
    cfg = RunConfig(
        agents=1,
        width=8.0,
        height=6.0,
        steps=10,
        seed=3,
        draw=True,
        web_port=0,
        open_browser=False,
        web_hold=False,
    )
    summary = run_swarm(cfg)
    assert seen["url"]
    assert summary["viewer_url"] == seen["url"]


def test_websocket_pushes_state_updates() -> None:
    from fastapi.testclient import TestClient

    from anthill.server import SimHub, create_app

    hub = SimHub()
    hub.set_state({"mode": "run", "step": 1})
    with TestClient(create_app(hub)) as client, client.websocket_connect("/api/ws") as ws:
        assert ws.receive_json()["step"] == 1
        hub.set_state({"mode": "run", "step": 2})
        assert ws.receive_json()["step"] == 2


def test_chat_endpoint_uses_handler_and_reports_errors() -> None:
    from fastapi.testclient import TestClient

    from anthill.server import SimHub, create_app

    hub = SimHub(chat_handler=lambda msg, state: f"echo {msg} @ {state.get('step')}")
    hub.set_state({"step": 7})
    client = TestClient(create_app(hub))
    assert client.post("/api/chat", json={"message": "hi"}).json() == {"response": "echo hi @ 7"}
    assert client.post("/api/chat", json={"message": " "}).status_code == 400
    assert client.get("/api/llm-status").json()["connected"] is True

    def boom(msg: str, state: dict) -> str:
        raise RuntimeError("provider down")

    hub.chat_handler = boom
    resp = client.post("/api/chat", json={"message": "hi"})
    assert resp.status_code == 502 and "provider down" in resp.json()["response"]
    assert client.get("/api/llm-status").json()["connected"] is False


def test_llm_chat_through_openai_client_against_fake_endpoint() -> None:
    """`--llm` chat works out of the box: `openai` is a core dependency."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from fastapi.testclient import TestClient

    from anthill.chat import make_llm_chat_handler
    from anthill.server import SimHub, create_app

    class FakeOpenAI(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "all robots idle"},
                    }
                ],
            }
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    try:
        handler = make_llm_chat_handler(
            model="fake", base_url=f"http://127.0.0.1:{fake.server_port}/v1", api_key="k"
        )
        hub = SimHub(chat_handler=handler, llm_model="fake")
        hub.set_state({"step": 1, "robots": []})
        resp = TestClient(create_app(hub)).post("/api/chat", json={"message": "status?"})
        assert resp.status_code == 200
        assert resp.json() == {"response": "all robots idle"}
    finally:
        fake.shutdown()
