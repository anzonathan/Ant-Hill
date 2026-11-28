"""Keyboard teleop: key mapping, takeover and handback, deadman stop, replay, MuJoCo keys."""

from __future__ import annotations

import threading
from pathlib import Path

from fastapi.testclient import TestClient

from anthill.control.teleop import GLFW_SPACE, GLFW_TAB, Drive, PressTeleop, keys_to_drive
from anthill.embodiments import make_diff_drive_robot, make_point_robot
from anthill.server import create_app
from tests.test_mission import _chat, _control, _free_target, _poses, _run, _runner


def test_keys_map_to_half_speed_and_shift_to_full() -> None:
    assert keys_to_drive(["w"]) == Drive(0.5, 0.0, 0.0)
    assert keys_to_drive(["W", "Shift"]) == Drive(1.0, 0.0, 0.0)
    assert keys_to_drive(["ArrowUp", "a", "q"]) == Drive(0.5, 0.5, 0.5)
    assert keys_to_drive(["w", "s"]).is_stop  # opposite keys cancel
    assert keys_to_drive(["d", "e"]) == Drive(0.0, -0.5, -0.5)
    assert keys_to_drive(["x", "space"]).is_stop


def test_sideways_turns_robots_that_cannot_strafe() -> None:
    diff = make_diff_drive_robot()
    cmd = Drive(0.0, 1.0, 0.0).to_command(diff)
    assert cmd.vy == 0.0 and cmd.wz == diff.max_angular_speed
    point = make_point_robot()
    if point.is_holonomic:
        assert Drive(0.0, 1.0, 0.0).to_command(point).vy == point.max_linear_speed


def test_keyboard_takes_over_a_task_and_chat_takes_it_back(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    sim = runner.sim
    assert sim is not None
    x, y = _free_target(runner)
    assert _chat(runner, hub, "move_robot", robot="ant_0", x=x, y=y)["ok"]
    assert sim.ants["ant_0"].current_task_id is not None

    start = sim.ants["ant_0"].state.pose
    assert _chat(runner, hub, "drive_robot", robot="ant_0", forward=1.0)["ok"]
    assert sim.ants["ant_0"].current_task_id is None  # task cancelled
    assert sim.view_state()["teleop"] == ["ant_0"]
    _run(runner, 25)
    assert sim.ants["ant_0"].state.pose.distance_to(start) > 0.1

    assert _chat(runner, hub, "move_robot", robot="ant_0", x=x, y=y)["ok"]
    assert sim.view_state()["teleop"] == []

    assert _chat(runner, hub, "drive_robot", robot="ant_9", forward=1.0)["ok"] is False


def test_teleop_records_changes_only_and_replays_identically(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    assert runner.sim is not None
    drives = [{"forward": 0.5}, {"forward": 0.5, "turn": 0.5}, {}]
    for args in drives:
        assert _chat(runner, hub, "drive_robot", robot="ant_1", **args)["ok"]
        _run(runner, 40)
    end_poses, end_step = _poses(runner), runner.sim.steps

    saved = _control(runner, hub, "save", name="Teleop")
    assert saved["ok"]
    other, other_hub = _runner(tmp_path)
    assert _control(other, other_hub, "load", file=saved["file"])["ok"]
    assert _control(other, other_hub, "resume")["ok"]
    while other.sim.steps < end_step:  # type: ignore[union-attr]
        other.run_frame(realtime=False)
    assert _poses(other) == end_poses


def test_teleop_endpoint_sends_changes_and_deadman_stops(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    assert runner.sim is not None
    api = TestClient(create_app(hub))
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            runner.run_frame(realtime=True)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        first = api.post("/api/teleop", json={"robot": "ant_2", "keys": ["w"]})
        assert first.status_code == 200 and first.json()["forward"] == 0.5
        again = api.post("/api/teleop", json={"robot": "ant_2", "keys": ["w"]})
        assert again.json()["response"] == "unchanged"  # heartbeat, not a new command
        assert runner.sim.teleop["ant_2"] == Drive(0.5, 0.0, 0.0)

        hub.TELEOP_TIMEOUT = 0.05  # no more heartbeats: the robot must stop
        deadline = threading.Event()
        for _ in range(100):
            if "ant_2" not in runner.sim.teleop:
                break
            deadline.wait(0.02)
        assert "ant_2" not in runner.sim.teleop

        missing = api.post("/api/teleop", json={"robot": "ant_9", "keys": ["w"]})
        assert missing.status_code == 400 and "unknown robot" in missing.json()["response"]
    finally:
        stop.set()
        thread.join(timeout=2)
    names = [c.name for c in runner.mission.commands]  # type: ignore[union-attr]
    assert names == ["drive_robot", "drive_robot"]  # start, deadman stop


def test_press_teleop_for_mujoco_viewer() -> None:
    teleop = PressTeleop(["a0", "a1"], step=0.25)
    for key in (ord("W"), ord("W"), ord("Q")):
        teleop.on_key(key)
    assert teleop.drive == Drive(0.5, 0.0, 0.25)
    emb = make_point_robot()
    cmds = teleop.commands({"a0": emb, "a1": emb})
    assert cmds["a0"].vx == 0.5 * emb.max_linear_speed and cmds["a1"].vx == 0.0
    teleop.on_key(GLFW_TAB)
    assert teleop.robot == "a1" and teleop.drive.is_stop
    teleop.on_key(ord("S"))
    teleop.on_key(GLFW_SPACE)
    assert teleop.drive.is_stop
    teleop.on_key(ord("1"))
    assert teleop.robot == "a0"
