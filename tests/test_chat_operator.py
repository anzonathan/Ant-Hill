"""Chat operator tests: streaming reasoning, tool calls, and chat-driven robot commands."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from anthill.backends.sim2d import Sim2DBackend
from anthill.chat import OperatorAgent, ThinkTagSplitter, make_llm_chat_handler
from anthill.core.ant import Ant
from anthill.core.types import AntState, Pose
from anthill.embodiments import make_point_robot
from anthill.run import _LiveSim
from anthill.server import SimHub, create_app
from anthill.worlds.builder import make_empty_world
from anthill.worlds.grid import RectObstacle


def _events(text: str) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_think_tags_split_across_chunks() -> None:
    splitter = ThinkTagSplitter()
    out: list[tuple[str, str]] = []
    for chunk in ["<thi", "nk>plan a", "route</th", "ink>Moving ", "ant_0."]:
        out += splitter.feed(chunk)
    out += splitter.flush()
    reasoning = "".join(t for k, t in out if k == "reasoning")
    content = "".join(t for k, t in out if k == "content")
    assert reasoning == "plan aroute"
    assert content == "Moving ant_0."


class _FakeCompletions:
    """Round 1: reasoning + a move_robot tool call. Round 2: a text answer."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            return [
                {"choices": [{"delta": {"reasoning": "ant_0 is closest. "}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "c1",
                                        "function": {"name": "move_robot", "arguments": '{"robot"'},
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "function": {"arguments": ': "ant_0", "x": 2, "y": 3}'},
                                    }
                                ]
                            }
                        }
                    ]
                },
            ]
        return [{"choices": [{"delta": {"content": "Sent ant_0 to (2, 3)."}}]}]


class _FakeClient:
    def __init__(self) -> None:
        self.chat = type("Chat", (), {"completions": _FakeCompletions()})()


def test_operator_streams_reasoning_runs_tools_and_reports_back() -> None:
    client = _FakeClient()
    agent = OperatorAgent(client=client, model="fake", confirm_with_llm=True)
    executed: list[tuple[str, dict]] = []

    def execute(name: str, args: dict) -> dict:
        executed.append((name, args))
        return {"ok": True, "detail": "ant_0 heading to (2.00, 3.00)"}

    events = list(agent.stream("send ant_0 to 2,3", {"robots": []}, execute=execute))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "reasoning"
    assert executed == [("move_robot", {"robot": "ant_0", "x": 2, "y": 3})]
    tool_events = [e for e in events if e["type"] == "tool"]
    assert [e["status"] for e in tool_events] == ["running", "complete"]
    assert "".join(e["delta"] for e in events if e["type"] == "content") == "Sent ant_0 to (2, 3)."
    assert kinds[-1] == "done"
    # The tool result was sent back to the model in round 2.
    second = client.chat.completions.calls[1]["messages"]
    assert second[-1]["role"] == "tool" and second[-1]["tool_call_id"] == "c1"


def test_operator_reports_status_without_second_llm_round() -> None:
    client = _FakeClient()
    agent = OperatorAgent(client=client, model="fake")

    def execute(name: str, args: dict) -> dict:
        return {"ok": True, "detail": "ant_0 heading to (2.00, 3.00): 3.6 m path"}

    events = list(agent.stream("send ant_0 to 2,3", {"robots": []}, execute=execute))
    content = "".join(e["delta"] for e in events if e["type"] == "content")
    assert content == (
        "Target: ant_0 → (2, 3)\nWorking out path…\n"
        "✓ ant_0 heading to (2.00, 3.00): 3.6 m path\n"
        "Done: 1 command sent."
    )
    assert len(client.chat.completions.calls) == 1  # no confirmation round
    assert events[-1]["type"] == "done"


def _live_sim() -> _LiveSim:
    world = make_empty_world(8.0, 6.0)
    world.rects.append(RectObstacle(x_min=4.0, y_min=0.0, x_max=4.5, y_max=4.0, name="wall"))
    backend = Sim2DBackend()
    backend.reset(world, seed=0)
    emb = make_point_robot()
    ants = []
    for i, (x, y) in enumerate([(1.0, 1.0), (1.0, 5.0)]):
        pose = Pose(x, y, 0.0)
        backend.spawn(emb, f"ant_{i}", pose)
        ants.append(
            Ant(name=f"ant_{i}", embodiment=emb, state=AntState(name=f"ant_{i}", pose=pose))
        )
    return _LiveSim(world, backend, ants, emb.footprint_radius, 0.15, {})


def test_live_sim_validates_and_applies_commands() -> None:
    sim = _live_sim()
    detail = sim.apply("move_robot", {"robot": "ant_0", "x": 7.0, "y": 1.0})
    assert "ant_0 heading to (7.00, 1.00)" in detail
    assert sim.ants["ant_0"].current_task_id == "cmd_1"
    assert sim.paths["ant_0"][-1] == (7.0, 1.0)

    with pytest.raises(ValueError, match="outside"):
        sim.apply("move_robot", {"robot": "ant_0", "x": 20, "y": 1})
    with pytest.raises(ValueError, match="unknown robot"):
        sim.apply("move_robot", {"robot": "ant_9", "x": 1, "y": 1})

    for _ in range(2000):
        sim.tick(None, None, realtime=False)
        if sim.tasks[-1].status.value != "in_progress":
            break
    assert sim.tasks[-1].status.value == "completed"
    pose = sim.ants["ant_0"].state.pose
    assert abs(pose.x - 7.0) < 0.3 and abs(pose.y - 1.0) < 0.3

    # A target just inside a wall is corrected to the nearest reachable point.
    snapped = sim.apply_detailed("move_robot", {"robot": "ant_1", "x": 4.25, "y": 2.0})
    assert "inside or too close to an obstacle" in snapped["detail"]
    assert "nearest reachable point" in snapped["detail"]

    assert sim.apply("stop_robot", {"robot": "all"}) == "stopped ant_0, ant_1"


class _FakeOpenAIStream(BaseHTTPRequestHandler):
    """OpenAI-compatible server that streams a tool call, then a confirmation."""

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        has_result = body["messages"][-1]["role"] == "tool"
        if has_result:
            deltas: list[dict[str, Any]] = [{"content": "<think>done</think>ant_1 is moving."}]
        else:
            deltas = [
                {"reasoning": "Free space at (6, 5). "},
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "move_robot",
                                "arguments": json.dumps({"robot": "ant_1", "x": 6, "y": 5}),
                            },
                        }
                    ]
                },
            ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta in deltas:
            chunk = {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": body["model"],
                "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, format: str, *args: object) -> None:
        del format, args


def test_chat_stream_end_to_end_moves_a_robot() -> None:
    fake = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAIStream)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    sim = _live_sim()
    hub = SimHub(
        chat_handler=make_llm_chat_handler(
            model="fake", base_url=f"http://127.0.0.1:{fake.server_port}/v1", api_key="k"
        ),
        llm_model="fake",
    )
    hub.set_state(sim.view_state())
    hub.accepting_commands = True
    stop = threading.Event()

    def sim_loop() -> None:
        while not stop.is_set():
            sim.tick(hub, None, realtime=True)

    loop = threading.Thread(target=sim_loop, daemon=True)
    loop.start()
    try:
        resp = TestClient(create_app(hub)).post(
            "/api/chat/stream", json={"message": "move ant_1 to the top right", "history": []}
        )
        events = _events(resp.text)
    finally:
        stop.set()
        loop.join(timeout=2)
        fake.shutdown()

    assert resp.status_code == 200
    assert events[0] == {"type": "reasoning", "delta": "Free space at (6, 5). "}
    tool_final = [e for e in events if e["type"] == "tool"][-1]
    assert tool_final["status"] == "complete", tool_final
    assert "ant_1 heading to (6.00, 5.00)" in tool_final["detail"]
    content = "".join(e["delta"] for e in events if e["type"] == "content")
    assert content.startswith("Target: ant_1 → (6, 5)\nWorking out path…\n✓ ant_1 heading to")
    assert content.endswith("Done: 1 command sent.")
    assert events[-1]["type"] == "done"
    assert sim.ants["ant_1"].current_task_id == "cmd_1"


def test_commands_rejected_when_sim_not_running() -> None:
    hub = SimHub()
    result = hub.execute("move_robot", {"robot": "ant_0", "x": 1, "y": 1})
    assert result["ok"] is False and "not running" in result["detail"]


def test_task_history_records_states_and_trajectory() -> None:
    sim = _live_sim()
    sim.apply("move_robot", {"robot": "ant_0", "x": 7.0, "y": 1.0})
    for _ in range(20):
        sim.tick(None, None, realtime=False)
    # Re-tasking the robot cancels cmd_1.
    sim.apply("move_robot", {"robot": "ant_0", "x": 2.0, "y": 1.0})
    for _ in range(3000):
        sim.tick(None, None, realtime=False)
        if sim.tasks[-1].status.value != "in_progress":
            break
    sim.apply("move_robot", {"robot": "ant_1", "x": 2.0, "y": 5.5})
    sim.apply("stop_robot", {"robot": "ant_1"})

    by_id = {t["id"]: t for t in sim.history.summaries()}
    assert [e["status"] for e in by_id["cmd_1"]["events"]] == ["in_progress", "cancelled"]
    assert by_id["cmd_1"]["events"][-1]["detail"] == "replaced by cmd_2"
    assert [e["status"] for e in by_id["cmd_2"]["events"]] == ["in_progress", "completed"]
    assert by_id["cmd_2"]["end_t"] > by_id["cmd_2"]["start_t"]
    assert by_id["cmd_3"]["status"] == "cancelled"
    assert by_id["cmd_3"]["events"][-1]["detail"] == "stopped by stop_robot"

    hub = SimHub()
    hub.task_history = sim.history
    client = TestClient(create_app(hub))
    listing = client.get("/api/tasks").json()["tasks"]
    assert {t["id"] for t in listing} == {"cmd_1", "cmd_2", "cmd_3"}
    detail = client.get("/api/tasks/cmd_2").json()
    samples = detail["samples"]
    assert len(samples) >= 5
    assert [s[0] for s in samples] == sorted(s[0] for s in samples)  # time-ordered
    last = samples[-1]
    assert abs(last[1] - 2.0) < 0.3 and abs(last[2] - 1.0) < 0.3
    assert detail["path"][-1] == [2.0, 1.0]
    assert client.get("/api/tasks/nope").status_code == 404


def test_model_selector_lists_and_switches_models() -> None:
    class _Models:
        def list(self) -> Any:
            return type("Page", (), {"data": [{"id": "qwen3:4b"}, {"id": "ibm/granite4:3b"}]})()

    client = _FakeClient()
    client.models = _Models()  # type: ignore[attr-defined]
    agent = OperatorAgent(client=client, model="ibm/granite4:3b")
    api = TestClient(create_app(SimHub(chat_handler=agent, llm_model=agent.model)))

    listed = api.get("/api/llm-models").json()
    assert listed == {"models": ["ibm/granite4:3b", "qwen3:4b"], "current": "ibm/granite4:3b"}

    assert api.post("/api/llm-model", json={"model": "qwen3:4b"}).status_code == 200
    assert agent.model == "qwen3:4b"
    assert api.get("/api/llm-status").json()["model"] == "qwen3:4b"
    assert api.post("/api/llm-model", json={"model": " "}).status_code == 400


def test_model_selector_reports_unreachable_provider() -> None:
    class _Down:
        def list(self) -> Any:
            raise ConnectionError("connection refused")

    client = _FakeClient()
    client.models = _Down()  # type: ignore[attr-defined]
    agent = OperatorAgent(client=client, model="m")
    resp = TestClient(create_app(SimHub(chat_handler=agent, llm_model="m"))).get("/api/llm-models")
    assert resp.status_code == 502 and "connection refused" in resp.json()["error"]


def test_reasoning_off_by_default_and_dropped_when_rejected() -> None:
    client = _FakeClient()
    agent = OperatorAgent(client=client, model="fake")
    list(agent.stream("hi", {"robots": []}))
    assert client.chat.completions.calls[0]["reasoning_effort"] == "none"

    class _Rejects(_FakeCompletions):
        def create(self, **kwargs: Any) -> list[dict[str, Any]]:
            if "reasoning_effort" in kwargs:
                raise ValueError("Unrecognized request argument supplied: reasoning_effort")
            return super().create(**kwargs)

    client = _FakeClient()
    client.chat.completions = _Rejects()
    agent = OperatorAgent(client=client, model="fake")
    events = list(agent.stream("hi", {"robots": []}))
    assert not [e for e in events if e["type"] == "error"]
    assert "reasoning_effort" not in client.chat.completions.calls[0]
    list(agent.stream("again", {"robots": []}))  # remembered: no second rejection
    assert "reasoning_effort" not in client.chat.completions.calls[1]


def test_same_target_for_two_robots_is_spread_out() -> None:
    import math

    sim = _live_sim()
    first = sim.apply_detailed("move_robot", {"robot": "ant_0", "x": 2.5, "y": 3})
    second = sim.apply_detailed("move_robot", {"robot": "ant_1", "x": 2.5, "y": 3})
    assert "moved from" not in first["detail"]
    assert "another robot already holds" in second["detail"]
    goal_0 = sim.ant_task["ant_0"].goal
    goal_1 = sim.ant_task["ant_1"].goal
    assert math.dist(goal_0, goal_1) >= 2 * sim.footprint


def test_corner_target_is_snapped_and_far_target_rejected() -> None:
    sim = _live_sim()
    corner = sim.apply_detailed("move_robot", {"robot": "ant_0", "x": 0, "y": 0})
    assert "nearest reachable point" in corner["detail"]
    gx, gy = sim.ant_task["ant_0"].goal
    assert 0 < gx < 1 and 0 < gy < 1
    with pytest.raises(ValueError, match=r"outside .*nearest free point is \(\d"):
        sim.apply_detailed("move_robot", {"robot": "ant_1", "x": 20, "y": 1})


_FOUR_ANTS = {"robots": [{"name": f"ant_{i}", "x": 1.0, "y": 1.0} for i in range(4)]}


def test_unknown_robot_in_message_is_answered_without_llm() -> None:
    client = _FakeClient()
    agent = OperatorAgent(client=client, model="fake")
    events = list(agent.stream("ant 7 should move to ant 2", _FOUR_ANTS, execute=lambda n, a: {}))
    content = "".join(e["delta"] for e in events if e["type"] == "content")
    assert content == "No such robot: ant_7. Robots in this world: ant_0, ant_1, ant_2, ant_3."
    assert client.chat.completions.calls == []  # no LLM call at all
    assert events[-1]["type"] == "done"


def test_tool_call_on_unknown_robot_is_not_executed_or_retried() -> None:
    class _CallsAnt7(_FakeCompletions):
        def create(self, **kwargs: Any) -> list[dict[str, Any]]:
            self.calls.append(kwargs)
            call = {
                "index": 0,
                "id": "c1",
                "function": {"name": "move_robot", "arguments": '{"robot":"ant_7","x":2,"y":3}'},
            }
            return [{"choices": [{"delta": {"tool_calls": [call]}}]}]

    client = _FakeClient()
    client.chat.completions = _CallsAnt7()
    agent = OperatorAgent(client=client, model="fake")
    executed: list[str] = []
    events = list(
        agent.stream("move the last robot", _FOUR_ANTS, execute=lambda n, a: executed.append(n))
    )
    assert executed == []
    assert len(client.chat.completions.calls) == 1  # not retried with another robot
    content = "".join(e["delta"] for e in events if e["type"] == "content")
    assert "✗ no such robot 'ant_7'" in content
    assert content.endswith("Done: 0 commands sent, 1 skipped (no such robot).")


def test_fake_status_lines_are_flagged_and_kept_out_of_history() -> None:
    class _Fakes(_FakeCompletions):
        def create(self, **kwargs: Any) -> list[dict[str, Any]]:
            self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
            text = "Target: ant_2 → (1, 1)\nWorking out path…\n✓ ant_2 heading to (1.00, 1.00)"
            return [{"choices": [{"delta": {"content": text}}]}]

    client = _FakeClient()
    client.chat.completions = _Fakes()
    agent = OperatorAgent(client=client, model="fake")
    history = [
        {"role": "user", "content": "move ant 1"},
        {
            "role": "assistant",
            "content": "Target: ant_1 → (2, 2)\n✓ ant_1 heading\nDone: 1 command sent.",
        },
    ]
    events = list(agent.stream("move ant 2", _FOUR_ANTS, history=history, execute=lambda n, a: {}))
    notices = [e["message"] for e in events if e["type"] == "notice"]
    assert notices and "did not call a tool" in notices[0]
    assert len(client.chat.completions.calls) == 2  # one bounded retry, then give up
    first = client.chat.completions.calls[0]["messages"]
    assert [m["role"] for m in first] == ["system", "user", "user"]  # status-only reply dropped
    retry = client.chat.completions.calls[1]["messages"]
    assert retry[-1]["role"] == "user" and "did not call a tool" in retry[-1]["content"]
    assert retry[-2]["role"] == "assistant"
