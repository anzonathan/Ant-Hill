"""Milestone 1 unit tests for Anthill core abstractions, Protocols, and scaffold."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

import anthill
from anthill import (
    AntState,
    Backend,
    BodyCommand,
    Collision,
    Colony,
    DriveType,
    Embodiment,
    GridWorld,
    MockQueen,
    MuJoCoBackend,
    NavigateSkill,
    Observation,
    Pose,
    Queen,
    RealBackend,
    Sim2DBackend,
    Skill,
    Task,
    TaskStatus,
    Trails,
    VLASkill,
    is_mujoco_available,
    make_backend,
)
from anthill.cli import build_parser
from anthill.worlds.loaders import resolve_asset_path


def test_pose_helpers() -> None:
    p1 = Pose(x=1.0, y=2.0, theta=0.5)
    p2 = Pose(x=4.0, y=6.0, theta=-0.5)
    assert p1.as_tuple() == (1.0, 2.0, 0.5)
    assert p1.position() == (1.0, 2.0)
    assert np.allclose(p1.as_array(), np.array([1.0, 2.0, 0.5]))
    assert pytest.approx(p1.distance_to(p2)) == 5.0
    assert pytest.approx(p1.distance_to((4.0, 6.0))) == 5.0


@pytest.mark.parametrize(
    ("drive", "vx", "vy", "wz"),
    [
        (DriveType.DIFF, 0.6, 0.0, -0.8),
        (DriveType.KIWI, 0.4, -0.3, 0.9),
        (DriveType.MECANUM, -0.5, 0.25, 0.4),
        (DriveType.HOLONOMIC, 0.3, 0.7, -0.2),
    ],
)
def test_embodiment_ik_fk_roundtrip(
    drive: DriveType,
    vx: float,
    vy: float,
    wz: float,
) -> None:
    emb = Embodiment(name=f"test_{drive.value}", drive=drive, wheel_radius=0.05, wheel_base=0.20)
    wheel_vels = emb.body_to_wheel_velocities(vx, vy, wz)
    rec_vx, rec_vy, rec_wz = emb.wheel_to_body_velocities(wheel_vels)
    assert pytest.approx(rec_vx, abs=1e-9) == vx
    assert pytest.approx(rec_vy, abs=1e-9) == vy
    assert pytest.approx(rec_wz, abs=1e-9) == wz


def test_trails_occupancy_pheromone_and_claims() -> None:
    trails = Trails(width=5.0, height=4.0, resolution=0.5)
    assert trails.rows == 8
    assert trails.cols == 10

    # Occupancy
    assert not trails.is_occupied(1.2, 1.2)
    trails.set_occupied(1.2, 1.2, True)
    assert trails.is_occupied(1.2, 1.2)
    assert trails.is_occupied(-0.1, 1.0)  # Out of bounds treated as occupied

    # Pheromone deposit, sample, evaporate
    trails.deposit(2.2, 1.7, amount=4.0)
    assert pytest.approx(trails.sample(2.2, 1.7)) == 4.0
    trails.evaporate(rate=0.25)
    assert pytest.approx(trails.sample(2.2, 1.7)) == 3.0

    # Atomic task claims
    assert trails.claim_task("t1", "ant_a") is True
    assert trails.claim_task("t1", "ant_a") is True  # Idempotent for same ant
    assert trails.claim_task("t1", "ant_b") is False  # Blocked for second ant
    assert trails.get_claimant("t1") == "ant_a"

    assert trails.release_task("t1", "ant_b") is False
    assert trails.release_task("t1", "ant_a") is True
    assert trails.claim_task("t1", "ant_b") is True

    trails.complete_task("t1")
    assert trails.get_claimant("t1") is None
    assert trails.claim_task("t1", "ant_a") is False  # Completed tasks cannot be re-claimed


def test_protocols_and_vla_skill() -> None:
    assert isinstance(Sim2DBackend(), Backend)
    assert isinstance(RealBackend(), Backend)
    assert isinstance(NavigateSkill(), Skill)
    assert isinstance(MockQueen("nearest_free"), Queen)

    emb = Embodiment(name="point", drive=DriveType.HOLONOMIC)
    ant = anthill.Ant(name="a0", embodiment=emb, state=AntState(name="a0"))
    obs = Observation(
        ranges=np.ones(8, dtype=np.float64),
        ray_angles=np.linspace(0.0, 2.0 * np.pi, 8, endpoint=False),
        max_range=5.0,
    )

    skill = VLASkill(
        policy=lambda o, instr: BodyCommand(vx=0.5 if instr == "go" else 0.0),
        max_steps=2,
    )
    assert isinstance(skill, Skill)
    skill.start(ant, "go")
    assert not skill.done()
    cmd = skill.step(ant, obs)
    assert cmd.vx == 0.5
    assert not skill.done()
    skill.step(ant, obs)
    assert skill.done()
    assert skill.success()


def test_colony_registration_and_snapshot() -> None:
    class DummyBackend:
        def __init__(self) -> None:
            self.spawned: dict[str, Pose] = {}

        def reset(self, world: Any, seed: int | None = None) -> None:
            pass

        def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
            self.spawned[name] = pose

        def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
            pass

        def get_state(self, name: str) -> AntState:
            return AntState(name=name, pose=self.spawned[name])

        def get_observation(self, name: str) -> Observation:
            return Observation(ranges=np.zeros(4), ray_angles=np.zeros(4), max_range=1.0)

        def check_collisions(self) -> list[Collision]:
            return []

        def render(self) -> None:
            pass

        def close(self) -> None:
            pass

    backend = DummyBackend()
    assert isinstance(backend, Backend)
    trails = Trails(width=10.0, height=10.0)
    colony = Colony(backend=backend, trails=trails)
    emb = Embodiment(name="kiwi", drive=DriveType.KIWI)
    colony.add_ant(emb, "ant_0", Pose(1.0, 2.0, 0.0))

    snap = colony.snapshot(step=5, sim_time=0.1)
    assert snap.step == 5
    assert snap.idle_ants == ("ant_0",)
    assert snap.ant_states["ant_0"].pose == Pose(1.0, 2.0, 0.0)


def test_mujoco_optional_import_and_make_backend() -> None:
    b2d = make_backend("sim2d")
    assert isinstance(b2d, Sim2DBackend)
    if not is_mujoco_available():
        with pytest.raises(ImportError, match="pip install -e"):
            MuJoCoBackend()
        with pytest.raises(ImportError, match="pip install -e"):
            make_backend("mujoco")


def test_cli_parser_and_asset_loader() -> None:
    parser = build_parser()
    args = parser.parse_args(["run", "--backend", "sim2d", "--agents", "6"])
    assert args.command == "run"
    assert args.backend == "sim2d"
    assert args.agents == 6

    with pytest.raises(FileNotFoundError, match="Robot asset"):
        resolve_asset_path("assets/nonexistent_robot.urdf")

    world = GridWorld(width=8.0, height=6.0)
    task = Task(id="t0", goal=(2.0, 3.0))
    assert world.width == 8.0
    assert task.status == TaskStatus.PENDING
