"""RealBackend against a fake MasterPi bridge on localhost (same UDP protocol)."""

from __future__ import annotations

import copy
import json
import math
import socket
import sys
import threading
import time

import pytest

from anthill.backends.base import Backend
from anthill.backends.real import (
    BRIDGE_MAX_V,
    BRIDGE_MAX_W,
    RealBackend,
    parse_address,
    real_embodiment,
    real_start_poses,
)
from anthill.core.embodiment import DriveType
from anthill.core.types import BodyCommand, Pose
from anthill.mission import SessionConfig
from anthill.session import build_session
from anthill.worlds.builder import make_empty_world, world_to_dict


class FakeBridge:
    """Records commands and answers like masterpi_server.py."""

    def __init__(self, sonar: float = 2.0) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self.sonar = sonar
        self.commands: list[dict] = []
        self._run = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.port}"

    def _loop(self) -> None:
        while self._run:
            try:
                data, addr = self.sock.recvfrom(1024)
            except (TimeoutError, OSError):
                continue
            msg = json.loads(data.decode())
            self.commands.append(msg)
            reply = {"range": self.sonar, "battery": 7.6, "seq": msg.get("seq", 0)}
            self.sock.sendto(json.dumps(reply).encode(), addr)

    def wait_for(self, n: int, timeout: float = 2.0) -> None:
        end = time.monotonic() + timeout
        while len(self.commands) < n and time.monotonic() < end:
            time.sleep(0.005)

    def close(self) -> None:
        self._run = False
        self._thread.join(timeout=1)
        self.sock.close()


@pytest.fixture
def bridge():
    b = FakeBridge()
    yield b
    b.close()


def _backend(bridge: FakeBridge, **kw) -> RealBackend:
    backend = RealBackend(robots=[bridge.address], **kw)
    backend.reset(make_empty_world(4.0, 3.0, 0.25), seed=0)
    backend.spawn(real_embodiment("masterpi"), "ant_0", Pose(0.5, 0.5, 0.0))
    return backend


def test_parse_address() -> None:
    assert parse_address("192.168.149.1") == ("192.168.149.1", 9100)
    assert parse_address("robot.local:9200") == ("robot.local", 9200)
    with pytest.raises(ValueError):
        parse_address("host:notaport")


def test_satisfies_backend_protocol() -> None:
    assert isinstance(RealBackend(), Backend)


def test_real_embodiment_is_diff_at_bridge_limits() -> None:
    emb = real_embodiment("masterpi")
    assert emb.drive is DriveType.DIFF
    assert emb.max_linear_speed <= BRIDGE_MAX_V
    assert emb.max_angular_speed <= BRIDGE_MAX_W


def test_sends_clipped_commands_and_reads_replies(bridge: FakeBridge) -> None:
    backend = _backend(bridge)
    try:
        backend.step({"ant_0": BodyCommand(vx=5.0, vy=1.0, wz=-9.0)}, 0.02)
        bridge.wait_for(1)
        sent = bridge.commands[0]
        assert sent["v"] == pytest.approx(BRIDGE_MAX_V)
        assert sent["w"] == pytest.approx(-BRIDGE_MAX_W)
        assert set(sent) == {"v", "w", "seq"}  # vy is never sent
        time.sleep(0.05)
        backend.step({"ant_0": BodyCommand()}, 0.02)
        status = backend.status()["ant_0"]
        assert status["connected"] and status["battery_v"] == pytest.approx(7.6)
        assert backend.links["ant_0"].sonar_range == pytest.approx(2.0)
    finally:
        backend.close()


def test_dead_reckoning_integrates_wall_clock(bridge: FakeBridge) -> None:
    backend = _backend(bridge)
    try:
        backend.step({"ant_0": BodyCommand(vx=0.2)}, 0.02)
        time.sleep(0.25)
        backend.step({"ant_0": BodyCommand()}, 0.02)
        x = backend.get_state("ant_0").pose.x
        # 0.2 m/s for ~0.25 s, whatever dt the loop claimed
        assert 0.5 + 0.035 < x < 0.5 + 0.08
        time.sleep(0.1)
        backend.step({"ant_0": BodyCommand()}, 0.02)
        assert backend.get_state("ant_0").pose.x == pytest.approx(x)  # stopped
    finally:
        backend.close()


def test_turning_and_scale_calibration(bridge: FakeBridge) -> None:
    backend = _backend(bridge, angular_scale=0.5)
    try:
        backend.step({"ant_0": BodyCommand(wz=1.0)}, 0.02)
        time.sleep(0.2)
        backend.step({"ant_0": BodyCommand()}, 0.02)
        theta = backend.get_state("ant_0").pose.theta
        assert 0.07 < theta < 0.15  # 1 rad/s * 0.5 scale * ~0.2 s
    finally:
        backend.close()


def test_sonar_blocks_forward_but_not_reverse() -> None:
    near = FakeBridge(sonar=0.05)
    backend = _backend(near)
    try:
        backend.step({"ant_0": BodyCommand()}, 0.02)
        near.wait_for(1)
        time.sleep(0.05)
        backend.step({"ant_0": BodyCommand(vx=0.2, wz=0.3)}, 0.02)
        near.wait_for(2)
        assert near.commands[1]["v"] == 0.0 and near.commands[1]["w"] == pytest.approx(0.3)
        backend.step({"ant_0": BodyCommand(vx=-0.1)}, 0.02)
        near.wait_for(3)
        assert near.commands[2]["v"] == pytest.approx(-0.1)
        obs = backend.get_observation("ant_0")
        assert obs.ranges[0] == pytest.approx(0.05)  # forward ray shows the sonar hit
    finally:
        backend.close()
        near.close()


def test_close_sends_stop(bridge: FakeBridge) -> None:
    backend = _backend(bridge)
    backend.step({"ant_0": BodyCommand(vx=0.2)}, 0.02)
    backend.close()
    bridge.wait_for(4)
    assert bridge.commands[-1]["v"] == 0.0 and bridge.commands[-1]["w"] == 0.0


def test_deepcopy_shares_the_live_link(bridge: FakeBridge) -> None:
    backend = _backend(bridge)
    try:
        assert copy.deepcopy(backend) is backend
    finally:
        backend.close()


def test_needs_one_address_per_robot() -> None:
    backend = RealBackend(robots=[])
    backend.reset(make_empty_world(4.0, 3.0, 0.25))
    with pytest.raises(ValueError, match="--robot"):
        backend.spawn(real_embodiment("masterpi"), "ant_0", Pose(0.5, 0.5, 0.0))
    backend.close()


def test_build_session_real_has_no_initial_goals(bridge: FakeBridge) -> None:
    config = SessionConfig(
        world=world_to_dict(make_empty_world(4.0, 3.0, 0.25)),
        backend="real",
        robots=[bridge.address],
    )
    sim = build_session(config)
    try:
        assert list(sim.ants) == ["ant_0"]
        assert sim.ants["ant_0"].active_skill is None
        assert (
            sim.ants["ant_0"].state.pose
            == real_start_poses(1, sim.footprint, sim.world.resolution)[0]
        )
        sim.tick(None, None, realtime=False)
        bridge.wait_for(1)
        assert bridge.commands[0]["v"] == 0.0
        assert SessionConfig.from_dict(config.to_dict()).robots == [bridge.address]
    finally:
        sim.backend.close()


def test_build_session_real_rejects_blocked_start(bridge: FakeBridge) -> None:
    config = SessionConfig(
        world=world_to_dict(make_empty_world(4.0, 0.4, 0.25)),  # too short for y=0.5
        backend="real",
        robots=[bridge.address],
    )
    with pytest.raises(ValueError, match="off the map or blocked"):
        build_session(config)


def test_navigate_drives_real_robot_toward_goal(bridge: FakeBridge) -> None:
    config = SessionConfig(
        world=world_to_dict(make_empty_world(4.0, 3.0, 0.25)),
        backend="real",
        robots=[bridge.address],
    )
    sim = build_session(config)
    try:
        sim.apply_detailed("move_robot", {"robot": "ant_0", "x": 2.0, "y": 0.5})
        for _ in range(10):
            sim.tick(None, None, realtime=True)
        bridge.wait_for(10)
        assert any(c["v"] > 0 for c in bridge.commands)
        assert (
            sim.ants["ant_0"].state.pose.x
            > real_start_poses(1, sim.footprint, sim.world.resolution)[0].x
        )
        assert math.isfinite(sim.ants["ant_0"].state.pose.theta)
    finally:
        sim.backend.close()


def test_four_foot_arena_plans_and_drives(bridge: FakeBridge) -> None:
    """4 ft x 4 ft floor at 5 cm cells: corner start, a path across, robot moves."""
    config = SessionConfig(
        world=world_to_dict(make_empty_world(1.22, 1.22, 0.05)),
        backend="real",
        robots=[bridge.address],
    )
    sim = build_session(config)
    try:
        start = sim.ants["ant_0"].state.pose
        assert (start.x, start.y) == pytest.approx((0.275, 0.275))  # >= 13 cm + 10 cm, cell centre
        out = sim.apply_detailed("move_robot", {"robot": "ant_0", "x": 1.0, "y": 0.275})
        assert out["task_id"]
        assert len(sim.paths["ant_0"]) >= 2
        for _ in range(10):
            sim.tick(None, None, realtime=True)
        assert sim.ants["ant_0"].state.pose.x > start.x
    finally:
        sim.backend.close()


def test_calibration_scales_speed_cap_and_turn_sign(bridge: FakeBridge) -> None:
    cal = {bridge.address: {"linear_scale": 0.5, "max_speed": 0.1, "turn_sign": -1}}
    backend = RealBackend(robots=[bridge.address], calibration=cal)
    backend.reset(make_empty_world(4.0, 3.0, 0.25))
    backend.spawn(real_embodiment("masterpi"), "ant_0", Pose(0.5, 0.5, 0.0))
    try:
        backend.step({"ant_0": BodyCommand(vx=0.3, wz=0.4)}, 0.02)
        bridge.wait_for(1)
        assert bridge.commands[0]["v"] == pytest.approx(0.1)  # capped
        assert bridge.commands[0]["w"] == pytest.approx(-0.4)  # flipped on the wire
        time.sleep(0.2)
        backend.step({"ant_0": BodyCommand()}, 0.02)
        pose = backend.get_state("ant_0").pose
        assert 0.5 + 0.005 < pose.x < 0.5 + 0.02  # 0.1 m/s * 0.5 scale * ~0.2 s
        assert pose.theta > 0  # the estimate still turns left, as intended
    finally:
        backend.close()


def test_calibration_file_round_trip(tmp_path) -> None:
    from anthill.backends.real import load_calibration_file, save_calibration_entry

    path = tmp_path / "calibration.json"
    assert load_calibration_file(path) == {}
    save_calibration_entry(path, "10.0.0.5", {"linear_scale": 0.8, "angular_scale": 0.7})
    save_calibration_entry(path, "10.0.0.6:9200", {"linear_scale": 1.1})
    save_calibration_entry(path, "10.0.0.5:9100", {"linear_scale": 0.9})  # same robot
    data = load_calibration_file(path)
    assert set(data) == {"10.0.0.5:9100", "10.0.0.6:9200"}
    assert data["10.0.0.5:9100"]["linear_scale"] == 0.9
    with pytest.raises(ValueError):
        save_calibration_entry(path, "10.0.0.7", {"linear_scale": 50})


def test_calibrate_script_against_fake_bridge(bridge: FakeBridge, tmp_path, monkeypatch) -> None:
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "deploy" / "calibrate.py"
    spec = importlib.util.spec_from_file_location("calibrate", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "STRAIGHT_S", 0.1)
    monkeypatch.setattr(mod, "SPIN_S", 0.1)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    answers = iter(["", "r", "", "1.2", "-0.1", "", "300"])  # Enter, right, 1.2 cm, ...
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    out = tmp_path / "cal.json"
    monkeypatch.setattr(sys, "argv", ["calibrate.py", bridge.address, "--file", str(out)])
    assert mod.main() == 0
    entry = json.loads(out.read_text())[bridge.address]
    assert entry["turn_sign"] == -1
    assert entry["linear_scale"] == pytest.approx(1.2 / 1.5, abs=1e-3)
    assert entry["angular_scale"] == pytest.approx(300 / 360, abs=1e-3)
    assert bridge.commands[-1] == {"v": 0.0, "w": 0.0, "seq": bridge.commands[-1]["seq"]}
