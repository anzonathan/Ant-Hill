"""Unit tests for NVIDIA Isaac Sim / Isaac Lab adapter (`anthill.adapters.isaac_sim`)."""

from __future__ import annotations

import pytest

from anthill import (
    Backend,
    BodyCommand,
    GridWorld,
    IsaacSimAdapter,
    LoopbackIsaacBridge,
    Pose,
    embodiment_to_isaac_articulation_cfg,
    is_isaac_sim_available,
    make_backend,
)
from anthill.adapters.isaac_sim import body_command_to_articulation_action
from anthill.embodiments import make_lekiwi, make_masterpi


def test_embodiment_to_isaac_articulation_cfg_and_action() -> None:
    lekiwi = make_lekiwi(require_assets=False)
    cfg = embodiment_to_isaac_articulation_cfg(lekiwi, prim_path="/World/Ants/lekiwi_0")

    assert cfg["prim_path"] == "/World/Ants/lekiwi_0"
    assert cfg["drive_type"] == "kiwi"
    assert cfg["actuators"]["wheels"]["control_mode"] == "velocity"
    assert cfg["actuators"]["arm"]["control_mode"] == "position"
    assert cfg["actuators"]["gripper"]["control_mode"] == "position"

    cmd = BodyCommand(
        vx=0.4,
        vy=0.2,
        wz=0.5,
        arm_positions={"shoulder_pan": 0.3, "elbow_flex": -0.4},
        gripper=0.8,
    )
    action = body_command_to_articulation_action(lekiwi, cmd, prim_path="/World/Ants/lekiwi_0")
    assert set(action.joint_velocities.keys()) == {"wheel_0", "wheel_1", "wheel_2"}
    assert action.joint_positions["shoulder_pan"] == pytest.approx(0.3)
    assert action.joint_positions["elbow_flex"] == pytest.approx(-0.4)
    assert action.joint_positions["gripper"] == pytest.approx(0.8)


def test_isaac_sim_adapter_with_loopback_bridge() -> None:
    bridge = LoopbackIsaacBridge(num_rays=8, max_range=5.0)
    adapter = make_backend("isaac", isaac_bridge=bridge)
    assert isinstance(adapter, IsaacSimAdapter)
    assert isinstance(adapter, Backend)

    world = GridWorld(width=8.0, height=8.0)
    adapter.reset(world, seed=10)

    masterpi = make_masterpi(require_assets=False)
    adapter.spawn(masterpi, "mp_0", Pose(2.0, 2.0, 0.0))
    assert "/World/Ants/mp_0" == bridge.spawned_configs["mp_0"]["prim_path"]

    adapter.step(
        {"mp_0": BodyCommand(vx=0.5, vy=0.1, wz=0.0, arm_positions={"arm_joint_1": 0.25})},
        dt=0.1,
    )
    state = adapter.get_state("mp_0")
    obs = adapter.get_observation("mp_0")

    assert state.pose.x > 2.0
    assert state.pose.y > 2.0
    assert state.joint_positions["arm_joint_1"] == pytest.approx(0.25)
    assert obs.ranges.shape == (8,)
    assert "mp_0" in bridge.last_actions
    assert len(bridge.last_actions["mp_0"].joint_velocities) == 4
    adapter.close()


def test_isaac_sim_missing_runtime_error() -> None:
    if not is_isaac_sim_available():
        with pytest.raises(ImportError, match="Isaac Sim runtime not detected"):
            make_backend("isaac")
