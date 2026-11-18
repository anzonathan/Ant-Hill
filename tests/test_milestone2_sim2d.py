"""Milestone 2 unit tests: embodiments, drive IK/FK sign conventions, Sim2DBackend, renderer."""

from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import pytest

from anthill.backends.sim2d import Sim2DBackend
from anthill.core.task import Task, TaskStatus
from anthill.core.types import BodyCommand, Pose
from anthill.embodiments import (
    make_diff_drive_robot,
    make_kiwi_robot,
    make_lekiwi,
    make_masterpi,
    make_mecanum_robot,
    make_point_robot,
)
from anthill.worlds import CircleObstacle, GridWorld, RectObstacle, make_warehouse_world


def test_embodiment_factories_and_missing_assets() -> None:
    pt = make_point_robot()
    kiwi = make_kiwi_robot()
    mec = make_mecanum_robot()
    diff = make_diff_drive_robot()
    lekiwi = make_lekiwi(require_assets=False)
    masterpi = make_masterpi(require_assets=False)

    assert pt.is_holonomic is True
    assert kiwi.is_holonomic is True
    assert mec.is_holonomic is True
    assert diff.is_holonomic is False
    assert lekiwi.arm is not None and lekiwi.arm.dof == 5
    assert masterpi.arm is not None and masterpi.arm.dof == 4

    with pytest.raises(FileNotFoundError, match="Robot asset"):
        make_lekiwi(asset_dir="assets/does_not_exist_lekiwi", require_assets=True)
    with pytest.raises(FileNotFoundError, match="Robot asset"):
        make_masterpi(asset_dir="assets/does_not_exist_masterpi", require_assets=True)


def test_kiwi_ik_sign_conventions_and_fk_roundtrip() -> None:
    kiwi = make_kiwi_robot(wheel_radius=0.05, wheel_base=0.15)
    # Default wheel angles: alpha_0 = 0 (+x), alpha_1 = 2pi/3, alpha_2 = 4pi/3
    # Pure +y velocity: wheel 0 at +x rolls in +y -> positive; wheels 1 & 2 negative
    w_y = kiwi.body_to_wheel_velocities(0.0, 0.5, 0.0)
    assert w_y[0] > 0.0
    assert w_y[1] < 0.0 and w_y[2] < 0.0
    assert pytest.approx(w_y[1]) == w_y[2]

    # Pure +x velocity: wheel 0 perpendicular to +x -> 0; wheel 1 < 0, wheel 2 > 0
    w_x = kiwi.body_to_wheel_velocities(0.5, 0.0, 0.0)
    assert pytest.approx(w_x[0], abs=1e-12) == 0.0
    assert w_x[1] < 0.0 and w_x[2] > 0.0
    assert pytest.approx(-w_x[1]) == w_x[2]

    # Pure +wz CCW rotation: all 3 wheels positive and equal
    w_z = kiwi.body_to_wheel_velocities(0.0, 0.0, 1.0)
    assert np.all(w_z > 0.0)
    assert np.allclose(w_z, w_z[0])

    # Random round-trip FK(IK(v)) == v
    rng = np.random.default_rng(123)
    for _ in range(25):
        vx, vy, wz = rng.uniform(-1.0, 1.0, size=3)
        omegas = kiwi.body_to_wheel_velocities(float(vx), float(vy), float(wz))
        rvx, rvy, rwz = kiwi.wheel_to_body_velocities(omegas)
        assert pytest.approx(rvx, abs=1e-9) == vx
        assert pytest.approx(rvy, abs=1e-9) == vy
        assert pytest.approx(rwz, abs=1e-9) == wz


def test_mecanum_ik_sign_conventions_and_fk_roundtrip() -> None:
    mec = make_mecanum_robot(wheel_radius=0.04, wheel_base=0.20, wheel_base_x=0.12)
    # Ordering: [FL, FR, RL, RR]
    # Pure +x forward: all 4 wheels equal and positive
    w_x = mec.body_to_wheel_velocities(0.4, 0.0, 0.0)
    assert np.all(w_x > 0.0)
    assert np.allclose(w_x, 0.4 / 0.04)

    # Pure +y strafe left: FL < 0, FR > 0, RL > 0, RR < 0
    w_y = mec.body_to_wheel_velocities(0.0, 0.4, 0.0)
    assert w_y[0] < 0.0 and w_y[1] > 0.0 and w_y[2] > 0.0 and w_y[3] < 0.0

    # Pure +wz CCW yaw: left wheels negative, right wheels positive
    w_z = mec.body_to_wheel_velocities(0.0, 0.0, 1.0)
    assert w_z[0] < 0.0 and w_z[2] < 0.0
    assert w_z[1] > 0.0 and w_z[3] > 0.0

    # Random round-trip FK(IK(v)) == v
    rng = np.random.default_rng(456)
    for _ in range(25):
        vx, vy, wz = rng.uniform(-1.0, 1.0, size=3)
        omegas = mec.body_to_wheel_velocities(float(vx), float(vy), float(wz))
        rvx, rvy, rwz = mec.wheel_to_body_velocities(omegas)
        assert pytest.approx(rvx, abs=1e-9) == vx
        assert pytest.approx(rvy, abs=1e-9) == vy
        assert pytest.approx(rwz, abs=1e-9) == wz


def test_sim2d_holonomic_vs_nonholonomic_and_limits() -> None:
    sim = Sim2DBackend(headless=True)
    sim.reset(GridWorld(width=10.0, height=10.0), seed=42)

    kiwi = make_kiwi_robot(max_linear_speed=1.0, max_linear_accel=10.0)
    diff = make_diff_drive_robot(max_linear_speed=1.0, max_linear_accel=10.0)
    sim.spawn(kiwi, "kiwi_0", Pose(2.0, 2.0, 0.0))
    sim.spawn(diff, "diff_0", Pose(2.0, 5.0, 0.0))

    # Command pure lateral +vy motion and excessive +vx
    for _ in range(10):
        sim.step(
            {
                "kiwi_0": BodyCommand(vx=0.0, vy=0.8, wz=0.0),
                "diff_0": BodyCommand(vx=5.0, vy=0.8, wz=0.0),
            },
            dt=0.05,
        )

    s_kiwi = sim.get_state("kiwi_0")
    s_diff = sim.get_state("diff_0")

    # Kiwi moved laterally in +y; diff drive did not move in +y and clamped vx to max_linear_speed
    assert s_kiwi.pose.y > 2.2
    assert pytest.approx(s_kiwi.pose.x, abs=1e-6) == 2.0
    assert pytest.approx(s_diff.pose.y, abs=1e-6) == 5.0
    assert s_diff.pose.x > 2.2
    assert s_diff.vx <= diff.max_linear_speed + 1e-9


def test_sim2d_collisions_stop_and_slide() -> None:
    world = GridWorld(
        width=8.0,
        height=8.0,
        circles=[CircleObstacle(x=3.0, y=2.0, radius=0.4, name="pillar")],
        rects=[RectObstacle(x_min=2.5, y_min=4.5, x_max=4.0, y_max=5.5, name="rack")],
    )
    sim = Sim2DBackend(collision_mode="stop", headless=True)
    sim.reset(world, seed=1)

    bot = make_point_robot(footprint_radius=0.2, max_linear_accel=50.0)
    sim.spawn(bot, "ant_c", Pose(2.3, 2.0, 0.0))
    sim.spawn(bot, "ant_r1", Pose(5.0, 2.0, 0.0))
    sim.spawn(bot, "ant_r2", Pose(5.5, 2.0, math.pi))

    # Drive ant_c into circular obstacle and ant_r1/ant_r2 into each other
    for _ in range(10):
        sim.step(
            {
                "ant_c": BodyCommand(vx=1.0),
                "ant_r1": BodyCommand(vx=1.0),
                "ant_r2": BodyCommand(vx=1.0),
            },
            dt=0.05,
        )
    cols = sim.check_collisions()
    kinds = {c.kind for c in cols}
    assert "robot_obstacle" in kinds
    assert "robot_robot" in kinds

    # Verify slide mode lets a robot slide parallel to a rectangular obstacle
    sim_slide = Sim2DBackend(collision_mode="slide", headless=True)
    sim_slide.reset(world, seed=1)
    sim_slide.spawn(bot, "slider", Pose(2.25, 4.7, 0.0))
    sim_slide.step({"slider": BodyCommand(vx=1.0, vy=1.0)}, dt=0.1)
    s_slider = sim_slide.get_state("slider")
    assert s_slider.pose.y > 4.7  # Slid along +y even though +x hit the rack


def test_sim2d_raycast_observation() -> None:
    world = GridWorld(
        width=10.0,
        height=10.0,
        circles=[CircleObstacle(x=4.0, y=2.0, radius=0.5, name="c1")],
        rects=[RectObstacle(x_min=1.5, y_min=4.0, x_max=2.5, y_max=5.0, name="r1")],
    )
    sim = Sim2DBackend(num_rays=4, max_range=8.0, headless=True)
    sim.reset(world, seed=0)
    sim.spawn(make_point_robot(), "scout", Pose(2.0, 2.0, 0.0))

    obs = sim.get_observation("scout")
    # 4 rays at 0 (+x -> hits circle c1 at x=3.5, dist=1.5),
    # pi/2 (+y -> hits rect r1 at y=4.0, dist=2.0),
    # pi (-x -> hits west wall at x=0.0, dist=2.0),
    # 3pi/2 (-y -> hits south wall at y=0.0, dist=2.0)
    assert obs.ranges.shape == (4,)
    assert pytest.approx(obs.ranges[0], abs=1e-6) == 1.5
    assert pytest.approx(obs.ranges[1], abs=1e-6) == 2.0
    assert pytest.approx(obs.ranges[2], abs=1e-6) == 2.0
    assert pytest.approx(obs.ranges[3], abs=1e-6) == 2.0


def test_sim2d_renderer_headless_frame_and_gif(tmp_path: Path) -> None:
    world = make_warehouse_world()
    trails = world.to_trails(inflation_radius=0.15)
    trails.deposit(2.0, 2.0, 3.0)

    sim = Sim2DBackend(headless=True, record_frames=True)
    sim.reset(world, seed=7)
    sim.spawn(make_kiwi_robot(), "ant_0", Pose(1.5, 1.5, 0.0))
    sim.set_overlay(
        trails=trails,
        paths={"ant_0": [(1.5, 1.5), (2.5, 1.5), (2.5, 3.0)]},
        tasks=[Task(id="t1", goal=(2.5, 3.0), status=TaskStatus.IN_PROGRESS)],
    )

    frame = sim.render_frame()
    assert frame.ndim == 3 and frame.shape[2] == 3
    sim.step({"ant_0": BodyCommand(vx=0.5, vy=0.2)}, dt=0.1)
    sim.render()

    png_path = sim.save_frame(tmp_path / "scene.png")
    gif_path = sim.save_gif(tmp_path / "scene.gif", fps=10)
    sim.close()

    assert png_path.exists() and png_path.stat().st_size > 0
    assert gif_path.exists() and gif_path.stat().st_size > 0


def test_sim2d_performance_20_robots_over_1000_steps_per_sec() -> None:
    world = make_warehouse_world(width=24.0, height=20.0)
    sim = Sim2DBackend(headless=True)
    sim.reset(world, seed=99)

    emb = make_kiwi_robot(footprint_radius=0.15)
    commands: dict[str, BodyCommand] = {}
    for i in range(20):
        name = f"ant_{i}"
        row, col = divmod(i, 5)
        pose = Pose(x=1.0 + col * 0.6, y=1.0 + row * 0.6, theta=0.1 * i)
        sim.spawn(emb, name, pose)
        commands[name] = BodyCommand(vx=0.3, vy=0.1, wz=0.2)

    # Warm-up step
    sim.step(commands, dt=0.02)

    num_steps = 500
    t0 = time.perf_counter()
    for _ in range(num_steps):
        sim.step(commands, dt=0.02)
    elapsed = time.perf_counter() - t0
    steps_per_sec = num_steps / max(elapsed, 1e-9)

    assert steps_per_sec > 1000.0, f"Expected >1000 steps/s for 20 robots, got {steps_per_sec:.1f}"
