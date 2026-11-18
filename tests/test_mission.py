"""Mission panel backend: recording, save/load, replay, jumps, branching, new sessions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from anthill.mission import Mission, SessionConfig, list_missions, load_mission
from anthill.server import SimCommand, SimHub, create_app
from anthill.session import MissionRunner
from anthill.worlds.builder import add_random_obstacles, make_empty_world, world_to_dict


def _config(agents: int = 3, seed: int = 5) -> SessionConfig:
    world = make_empty_world(10.0, 7.0, 0.25)
    add_random_obstacles(world, n=4, seed=seed)
    return SessionConfig(world=world_to_dict(world), agents=agents, seed=seed)


def _runner(tmp_path: Path) -> tuple[MissionRunner, SimHub]:
    hub = SimHub()
    runner = MissionRunner(hub, tmp_path / "missions", run_id="test-run")
    runner.KEYFRAME_EVERY = 100
    runner.start(_config())
    runner._keyframe_every = 100
    return runner, hub


def _control(runner: MissionRunner, hub: SimHub, action: str, **args: Any) -> dict[str, Any]:
    command = SimCommand(name=action, args=args)
    hub._controls.put(command)
    runner.run_frame(realtime=False)
    assert command.result is not None
    return command.result


def _chat(runner: MissionRunner, hub: SimHub, tool: str, **args: Any) -> dict[str, Any]:
    command = SimCommand(name=tool, args=args)
    hub._commands.put(command)
    runner.run_frame(realtime=False)
    assert command.result is not None
    return command.result


def _run(runner: MissionRunner, frames: int) -> None:
    for _ in range(frames):
        runner.run_frame(realtime=False)


def _poses(runner: MissionRunner) -> list[tuple[float, float, float]]:
    assert runner.sim is not None
    return [(a.state.pose.x, a.state.pose.y, a.state.pose.theta) for a in runner.sim.ants.values()]


def _free_target(runner: MissionRunner) -> tuple[float, float]:
    assert runner.sim is not None
    occ = runner.sim._occupancy
    world = runner.sim.world
    for y in (1.0, 2.0, 3.0, 5.0):
        for x in (1.0, 2.0, 5.0, 8.0):
            row, col = world.world_to_cell(x, y)
            if not occ[row, col]:
                return x, y
    raise AssertionError("no free target")


def test_record_save_load_replays_identically(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    _run(runner, 120)
    x, y = _free_target(runner)
    assert _chat(runner, hub, "move_robot", robot="ant_1", x=x, y=y)["ok"]
    _run(runner, 150)
    assert _chat(runner, hub, "stop_robot", robot="ant_0")["ok"]
    assert _control(runner, hub, "checkpoint", label="after stop")["ok"]
    _run(runner, 200)
    end_poses, end_step = _poses(runner), runner.sim.steps  # type: ignore[union-attr]

    saved = _control(runner, hub, "save", name="Detour test")
    assert saved["ok"] and saved["file"] == "detour-test.json"
    mission = load_mission(tmp_path / "missions" / "detour-test.json")
    assert [c.name for c in mission.commands] == ["move_robot", "stop_robot"]
    assert mission.checkpoints[0].label == "after stop"
    assert mission.end_step == end_step
    assert list_missions(tmp_path / "missions")[0]["name"] == "Detour test"

    # Load into a fresh runner: paused at step 0, then replay to the end.
    other, other_hub = _runner(tmp_path)
    assert _control(other, other_hub, "load", file="detour-test.json")["ok"]
    assert other.paused and other.sim.steps == 0  # type: ignore[union-attr]
    assert other.session_view()["is_replaying"]
    assert _control(other, other_hub, "resume")["ok"]
    while other.sim.steps < end_step:  # type: ignore[union-attr]
        other.run_frame(realtime=False)
    assert _poses(other) == end_poses
    assert not other.session_view()["is_replaying"]
    statuses = {t["id"]: t["status"] for t in other.sim.history.summaries()}  # type: ignore[union-attr]
    assert statuses["cmd_1"] in ("completed", "in_progress", "failed")
    assert statuses["task_0"] == "cancelled" or statuses["task_0"] == "completed"


def test_goto_any_step_matches_original_run(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    x, y = _free_target(runner)
    seen: dict[int, list[tuple[float, float, float]]] = {}
    while runner.sim.steps < 420:  # type: ignore[union-attr]
        if runner.sim.steps == 50:  # type: ignore[union-attr]
            assert _chat(runner, hub, "move_robot", robot="ant_2", x=x, y=y)["ok"]
        else:
            runner.run_frame(realtime=False)
        if runner.sim.steps in (49, 51, 230, 333):  # type: ignore[union-attr]
            seen[runner.sim.steps] = _poses(runner)  # type: ignore[union-attr]
    assert runner._keyframes, "keyframes should be recorded"

    for step in (333, 51, 230, 49):  # backward and forward, across keyframes
        result = _control(runner, hub, "goto", step=step)
        assert result["ok"], result
        assert runner.sim.steps == step  # type: ignore[union-attr]
        assert runner.paused
        assert _poses(runner) == seen[step]
    # Jumping before the command and resuming replays it.
    _control(runner, hub, "resume")
    while runner.sim.steps < 333:  # type: ignore[union-attr]
        runner.run_frame(realtime=False)
    assert _poses(runner) == seen[333]


def test_new_command_while_replaying_branches_recording(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    x, y = _free_target(runner)
    _run(runner, 100)
    _control(runner, hub, "checkpoint", label="early")
    _run(runner, 100)
    assert _chat(runner, hub, "move_robot", robot="ant_0", x=x, y=y)["ok"]
    _run(runner, 100)
    _control(runner, hub, "checkpoint", label="late")
    assert len(runner.mission.commands) == 1  # type: ignore[union-attr]

    _control(runner, hub, "goto", step=150)
    result = _chat(runner, hub, "stop_robot", robot="all")
    assert result["ok"] and "branched at step 150" in result["detail"]
    mission = runner.mission
    assert mission is not None
    assert [(c.step, c.name) for c in mission.commands] == [(150, "stop_robot")]
    assert [c.label for c in mission.checkpoints] == ["early"]
    assert mission.end_step == 150
    assert all(k <= 150 for k in runner._keyframes)
    assert runner.notice and "dropped 1 later command" in runner.notice


def test_new_session_options_and_map_editor(tmp_path: Path) -> None:
    runner, hub = _runner(tmp_path)
    first_id = runner.session_id
    result = _control(
        runner,
        hub,
        "new_session",
        agents=2,
        seed=9,
        embodiment="kiwi",
        map="blank",
        random_obstacles=3,
        name="Blank kiwi",
    )
    assert result["ok"], result
    assert runner.session_id == first_id + 1
    assert runner.mission.name == "Blank kiwi"  # type: ignore[union-attr]
    assert runner.mission.config.agents == 2  # type: ignore[union-attr]
    assert len(runner.sim.ants) == 2  # type: ignore[union-attr]
    assert hub.task_history is runner.sim.history  # type: ignore[union-attr]

    bad = _control(runner, hub, "new_session", agents=0)
    assert not bad["ok"] and "agents" in bad["detail"]

    # Draw a new map: editor opens, chat commands are refused, submitted map starts it.
    assert _control(runner, hub, "new_session", map="draw", agents=1)["ok"]
    _, state = hub.snapshot()
    assert state["mode"] == "edit" and state["cancellable"] is True
    assert not hub.accepting_commands
    assert not _control(runner, hub, "pause")["ok"]
    assert _control(runner, hub, "cancel_edit")["ok"]
    assert hub.accepting_commands

    _control(runner, hub, "new_session", map="draw", agents=1)
    hub.submit_world(make_empty_world(6.0, 4.0, 0.25))
    runner.run_frame(realtime=False)
    assert runner.sim.world.width == 6.0  # type: ignore[union-attr]
    assert len(runner.sim.ants) == 1  # type: ignore[union-attr]
    _, state = hub.snapshot()
    assert state["mode"] == "run" and state["session"]["id"] == runner.session_id


def test_mission_endpoints(tmp_path: Path) -> None:
    hub = SimHub()
    client = TestClient(create_app(hub))
    # No runner yet: controls are refused immediately.
    res = client.post("/api/session/pause", json={})
    assert res.status_code == 400 and "not available" in res.json()["response"]

    runner = MissionRunner(hub, tmp_path / "m")
    runner.start(_config(), name="Endpoint mission")
    _control(runner, hub, "save")
    listing = client.get("/api/missions").json()
    assert listing["missions"][0]["file"] == "endpoint-mission.json"
    raw = client.get("/api/missions/endpoint-mission.json")
    assert raw.status_code == 200
    assert Mission.from_dict(json.loads(raw.content)).name == "Endpoint mission"
    assert client.get("/api/missions/..%2Fsecret.json").status_code == 404
    assert client.get("/api/missions/missing.json").status_code == 404


def test_run_swarm_replays_mission_file(tmp_path: Path) -> None:
    from anthill.run import RunConfig, run_swarm

    runner, hub = _runner(tmp_path)
    _run(runner, 30)
    _control(runner, hub, "save", name="cli replay")
    cfg = RunConfig(
        web=True,
        open_browser=False,
        web_port=0,
        web_hold=False,
        steps=40,
        mission=str(tmp_path / "missions" / "cli-replay.json"),
        mission_dir=str(tmp_path / "missions"),
    )
    summary = run_swarm(cfg)
    assert summary["agents"] == 3  # from the mission, not RunConfig.agents
    assert summary["steps"] == 40
