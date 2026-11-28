"""Robot model registry, URDF upload, and MuJoCo sessions started from the web app."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from anthill.backends.mujoco_backend import is_mujoco_available
from anthill.mission import SessionConfig
from anthill.robots import list_models, make_embodiment, save_upload
from anthill.server import SimCommand, SimHub, create_app
from anthill.session import MissionRunner
from anthill.worlds.builder import make_empty_world, world_to_dict

needs_mujoco = pytest.mark.skipif(not is_mujoco_available(), reason="mujoco not installed")

BOX_URDF = """<?xml version="1.0"?>
<robot name="box_bot">
  <link name="base">
    <inertial>
      <mass value="2"/>
      <inertia ixx="0.1" iyy="0.1" izz="0.1" ixy="0" ixz="0" iyz="0"/>
    </inertial>
    <visual><geometry><box size="0.4 0.2 0.1"/></geometry></visual>
    <collision><geometry><box size="0.4 0.2 0.1"/></geometry></collision>
  </link>
</robot>
"""


def _file(name: str, text: str) -> dict[str, str]:
    return {"name": name, "data": base64.b64encode(text.encode()).decode()}


def test_builtins_and_profiles_are_listed() -> None:
    ids = [m.id for m in list_models()]
    assert ids[:4] == ["point", "kiwi", "diff", "mecanum"]
    if Path("assets/lekiwi/LeKiwi.urdf").exists():
        assert "lekiwi" in ids
        assert not any(i.startswith("urdf:lekiwi/") for i in ids)  # profile, not generic
    with pytest.raises(ValueError, match="unknown robot model"):
        make_embodiment("tank")


def test_model_path_cannot_escape_assets(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not found"):
        make_embodiment("urdf:../../etc/passwd", asset_root=tmp_path)


@needs_mujoco
def test_upload_compiles_lists_and_sizes_the_model(tmp_path: Path) -> None:
    model = save_upload("Box Bot", [_file("box_bot.urdf", BOX_URDF)], asset_root=tmp_path)
    assert model.id == "urdf:uploads/box-bot/box_bot.urdf" and model.kind == "uploaded"
    assert model.id in [m.id for m in list_models(tmp_path)]
    emb = make_embodiment(model.id, asset_root=tmp_path)
    assert emb.is_holonomic
    assert 0.2 <= emb.footprint_radius <= 0.3  # half-diagonal of a 0.4 x 0.2 box ~ 0.22


@needs_mujoco
def test_bad_uploads_are_rejected_and_leave_nothing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="only"):
        save_upload("x", [_file("run.sh", "rm -rf /")], asset_root=tmp_path)
    with pytest.raises(ValueError, match="exactly one model file"):
        save_upload("x", [_file("a.urdf", BOX_URDF), _file("b.urdf", BOX_URDF)], tmp_path)
    with pytest.raises(ValueError, match="could not load"):
        save_upload("broken", [_file("broken.urdf", "<robot><link/></robot")], tmp_path)
    assert not (tmp_path / "uploads" / "broken").exists()
    save_upload("dup", [_file("dup.urdf", BOX_URDF)], tmp_path)
    with pytest.raises(ValueError, match="already exists"):
        save_upload("dup", [_file("dup.urdf", BOX_URDF)], tmp_path)


@needs_mujoco
def test_robot_model_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # ASSET_ROOT is the relative path "assets"
    api = TestClient(create_app(SimHub()))
    upload = {"name": "box", "files": [_file("b.urdf", BOX_URDF)]}
    reply = api.post("/api/robot-models", json=upload)
    assert reply.status_code == 200, reply.text
    ids = [m["id"] for m in api.get("/api/robot-models").json()["models"]]
    assert "urdf:uploads/box/b.urdf" in ids
    bad = api.post("/api/robot-models", json={"name": "x", "files": [_file("x.exe", "MZ")]})
    assert bad.status_code == 400


def _cmd(runner: MissionRunner, hub: SimHub, tool: str, **args: Any) -> dict[str, Any]:
    command = SimCommand(name=tool, args=args)
    hub._commands.put(command)
    runner.run_frame(realtime=False)
    assert command.result is not None
    return command.result


def _ctl(runner: MissionRunner, hub: SimHub, action: str, **args: Any) -> dict[str, Any]:
    command = SimCommand(name=action, args=args)
    hub._controls.put(command)
    runner.run_frame(realtime=False)
    assert command.result is not None
    return command.result


def _mujoco_config(**overrides: Any) -> SessionConfig:
    base = {"world": world_to_dict(make_empty_world(8.0, 6.0, 0.25)), "agents": 2,
            "embodiment": "point", "seed": 4, "backend": "mujoco"}
    return SessionConfig(**{**base, **overrides})


@needs_mujoco
def test_mujoco_session_runs_chat_and_keyboard_and_replays(tmp_path: Path) -> None:
    hub = SimHub()
    runner = MissionRunner(hub, tmp_path, show_mujoco_window=False)
    runner.start(_mujoco_config())
    assert runner.session_view()["config"]["backend"] == "mujoco"
    for _ in range(50):
        runner.run_frame(realtime=False)
    assert _cmd(runner, hub, "move_robot", robot="ant_0", x=6.0, y=3.0)["ok"]
    assert _cmd(runner, hub, "drive_robot", robot="ant_1", forward=0.5, turn=0.4)["ok"]
    for _ in range(60):
        runner.run_frame(realtime=False)
    assert _cmd(runner, hub, "drive_robot", robot="ant_1")["ok"]
    for _ in range(30):
        runner.run_frame(realtime=False)
    assert runner.sim is not None
    end = [a.state.pose.as_tuple() for a in runner.sim.ants.values()]
    steps = runner.sim.steps
    saved = _ctl(runner, hub, "save", name="mj")

    other_hub = SimHub()
    other = MissionRunner(other_hub, tmp_path, show_mujoco_window=False)
    other.start(_mujoco_config())
    assert _ctl(other, other_hub, "load", file=saved["file"])["ok"]
    assert other.mission is not None and other.mission.config.backend == "mujoco"
    assert _ctl(other, other_hub, "resume")["ok"]
    while other.sim.steps < steps:  # type: ignore[union-attr]
        other.run_frame(realtime=False)
    assert [a.state.pose.as_tuple() for a in other.sim.ants.values()] == end  # type: ignore[union-attr]


@needs_mujoco
def test_new_session_control_validates_backend_and_robot_count(tmp_path: Path) -> None:
    hub = SimHub()
    runner = MissionRunner(hub, tmp_path, show_mujoco_window=False)
    runner.start(_mujoco_config(backend="sim2d"))
    assert _ctl(runner, hub, "new_session", backend="mujoco", agents=2)["ok"]
    assert runner.mission is not None and runner.mission.config.backend == "mujoco"
    assert not _ctl(runner, hub, "new_session", backend="isaac")["ok"]
    assert not _ctl(runner, hub, "new_session", backend="mujoco", agents=9)["ok"]
    assert not _ctl(runner, hub, "new_session", embodiment="tank")["ok"]


class _FakeWindow:
    def __init__(self, on_key: Any = None) -> None:
        self.on_key = on_key
        self.error = "The MuJoCo 3D window needs mjpython on macOS."
        self.shown: list[object] = []

    def show(self, backend: Any, key: object) -> None:
        self.shown.append(key)

    def close(self) -> None:
        pass


@needs_mujoco
def test_window_keys_drive_robots_and_errors_become_a_notice(tmp_path: Path) -> None:
    hub = SimHub()
    runner = MissionRunner(hub, tmp_path, show_mujoco_window=True)
    runner.window = _FakeWindow(on_key=runner._on_window_key)
    runner.start(_mujoco_config())
    assert runner.window.shown and runner.notice and "mjpython" in runner.notice

    runner._on_window_key(ord("W"))  # viewer thread: queue a drive for ant_0
    runner.run_frame(realtime=False)
    assert runner.sim is not None and "ant_0" in runner.sim.teleop
    runner._on_window_key(258)  # Tab: release ant_0, select ant_1
    runner.run_frame(realtime=False)
    assert "ant_0" not in runner.sim.teleop
    assert [c.name for c in runner.mission.commands] == ["drive_robot"] * 3  # type: ignore[union-attr]
