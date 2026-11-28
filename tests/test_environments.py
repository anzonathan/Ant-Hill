"""Saved environments (named maps) and the MasterPi robot model in the 2D simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from anthill.cli import build_parser
from anthill.environments import (
    list_environments,
    load_environment,
    resolve_environment,
    save_environment,
)
from anthill.mission import SessionConfig
from anthill.robots import list_models, make_embodiment
from anthill.server import SimCommand, SimHub, create_app
from anthill.session import MissionRunner
from anthill.worlds.builder import add_random_obstacles, make_empty_world, world_to_dict

REPO_ENVIRONMENTS = Path(__file__).resolve().parents[1] / "environments"


def _runner(tmp_path: Path) -> tuple[MissionRunner, SimHub]:
    hub = SimHub()
    runner = MissionRunner(
        hub, tmp_path / "missions", run_id="t", environment_dir=tmp_path / "environments"
    )
    world = make_empty_world(10.0, 7.0, 0.25)
    add_random_obstacles(world, n=3, seed=1)
    runner.start(SessionConfig(world=world_to_dict(world), agents=2, seed=1))
    return runner, hub


def _control(runner: MissionRunner, hub: SimHub, action: str, **args: Any) -> dict[str, Any]:
    command = SimCommand(name=action, args=args)
    hub._controls.put(command)
    runner.run_frame(realtime=False)
    assert command.result is not None
    return command.result


def test_shipped_four_foot_arena() -> None:
    world = load_environment(REPO_ENVIRONMENTS, "arena-4ft")
    assert (world.width, world.height, world.resolution) == (1.22, 1.22, 0.05)
    names = {e["id"]: e["name"] for e in list_environments(REPO_ENVIRONMENTS)}
    assert names["arena-4ft"] == "4 ft x 4 ft arena"


def test_save_list_load_round_trip(tmp_path: Path) -> None:
    world = make_empty_world(3.0, 2.0, 0.1)
    add_random_obstacles(world, n=2, seed=3)
    env = save_environment(tmp_path, "Lab Floor #2", world, description="by the door")
    assert env["id"] == "lab-floor-2" and env["obstacles"] == 2
    loaded = load_environment(tmp_path, "lab-floor-2")
    assert world_to_dict(loaded) == world_to_dict(world)
    with pytest.raises(ValueError, match="already exists"):
        save_environment(tmp_path, "lab floor 2", world)
    save_environment(tmp_path, "lab floor 2", make_empty_world(1, 1, 0.05), overwrite=True)
    assert load_environment(tmp_path, "lab-floor-2").width == 1


def test_bare_map_editor_file_loads(tmp_path: Path) -> None:
    (tmp_path / "editor-download.json").write_text(
        json.dumps(world_to_dict(make_empty_world(2, 2)))
    )
    (tmp_path / "broken.json").write_text("{not json")
    assert [e["id"] for e in list_environments(tmp_path)] == ["editor-download"]


def test_rejects_paths_outside_the_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        resolve_environment(tmp_path, "../secrets")
    with pytest.raises(ValueError, match="not found"):
        resolve_environment(tmp_path, "nope")
    with pytest.raises(ValueError, match="name"):
        save_environment(tmp_path, "   ", make_empty_world(1, 1))


def test_save_current_map_then_start_from_it(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    saved = _control(runner, hub, "save_environment", name="Ten by seven")
    assert saved["ok"], saved
    assert saved["environment"]["obstacles"] == 3
    saved_world = runner.mission.config.world  # type: ignore[union-attr]

    save_environment(tmp_path / "environments", "Arena", make_empty_world(1.22, 1.22, 0.05))
    out = _control(
        runner,
        hub,
        "new_session",
        map="environment",
        environment="arena",
        agents=1,
        embodiment="masterpi",
    )
    assert out["ok"], out
    config = runner.mission.config  # type: ignore[union-attr]
    assert (config.world["width"], config.world["resolution"]) == (1.22, 0.05)
    assert config.embodiment == "masterpi"

    back = _control(runner, hub, "new_session", map="environment", environment="ten-by-seven")
    assert back["ok"] and runner.mission.config.world == saved_world  # type: ignore[union-attr]

    missing = _control(runner, hub, "new_session", map="environment", environment="gone")
    assert not missing["ok"] and "not found" in missing["detail"]


def test_environments_endpoint(tmp_path: Path) -> None:
    hub = SimHub()
    hub.environment_dir = tmp_path
    save_environment(tmp_path, "Arena", make_empty_world(1.22, 1.22, 0.05))
    client = TestClient(create_app(hub))
    data = client.get("/api/environments").json()
    assert [e["id"] for e in data["environments"]] == ["arena"]


def test_masterpi_listed_without_urdf(tmp_path: Path) -> None:
    models = {m.id: m for m in list_models(tmp_path)}  # empty asset folder
    assert "masterpi" in models and "6 × 8 in" in models["masterpi"].label
    emb = make_embodiment("masterpi", tmp_path)
    assert emb.footprint_radius == pytest.approx(0.13)  # half-diagonal of 6 x 8 in


def test_cli_environment_flag() -> None:
    args = build_parser().parse_args(["run", "--environment", "arena-4ft"])
    assert args.environment == "arena-4ft"
