"""Milestone 6 tests: MJCF generation and optional MuJoCo backend parity."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from anthill.backends.mjcf import build_scene_xml, scene_summary
from anthill.backends.mujoco_backend import MuJoCoBackend, is_mujoco_available
from anthill.core.types import BodyCommand, Pose
from anthill.embodiments import make_kiwi_robot, make_lekiwi
from anthill.worlds import make_warehouse_world


def test_scene_xml_contains_robots_and_obstacles() -> None:
    world = make_warehouse_world()
    xml = build_scene_xml(
        world,
        [
            (make_kiwi_robot(), "ant_0", Pose(1.0, 1.0, 0.0)),
            (make_lekiwi(require_assets=False), "ant_1", Pose(2.0, 2.0, 0.5)),
        ],
    )
    ET.fromstring(xml)
    summary = scene_summary(world, [])
    assert "obstacle_rack_a1" in xml
    assert "ant_0_base" in xml and "ant_1_base" in xml
    assert summary["geom_count"] > 0
    assert "<mujoco" in summary["xml"]


@pytest.mark.skipif(not is_mujoco_available(), reason="mujoco extra not installed")
def test_mujoco_backend_step_observation_and_collisions() -> None:
    world = make_warehouse_world()
    backend = MuJoCoBackend(headless=True)
    backend.reset(world, seed=3)
    backend.spawn(make_kiwi_robot(), "ant_0", Pose(1.5, 1.5, 0.0))

    for _ in range(10):
        backend.step({"ant_0": BodyCommand(vx=0.4, vy=0.1)}, dt=0.05)

    state = backend.get_state("ant_0")
    obs = backend.get_observation("ant_0")
    assert state.pose.x > 1.5
    assert obs.ranges.shape == (16,)
    assert isinstance(backend.check_collisions(), list)
    backend.close()
