"""Tests for the local browser viewer used by `anthill run --web`."""

from __future__ import annotations

import json
import urllib.request

from anthill import Ant, AntState, Pose, Task
from anthill.core.task import TaskStatus
from anthill.embodiments import make_kiwi_robot
from anthill.run import RunConfig, run_swarm
from anthill.viewer import WebViewer, build_view_state
from anthill.worlds.builder import make_empty_world


def test_web_viewer_serves_html_and_state() -> None:
    world = make_empty_world(8.0, 6.0)
    embodiment = make_kiwi_robot()
    ant = Ant(
        name="ant_0",
        embodiment=embodiment,
        state=AntState(name="ant_0", pose=Pose(1.0, 2.0, 0.25)),
    )
    tasks = [Task(id="t0", goal=(4.0, 4.0), status=TaskStatus.IN_PROGRESS)]
    state = build_view_state(world, [ant], tasks, {"ant_0": [(1.0, 2.0), (4.0, 4.0)]})

    viewer = WebViewer(port=0, open_browser=False)
    try:
        viewer.start()
        viewer.set_state(state)

        with urllib.request.urlopen(viewer.url, timeout=2.0) as response:
            html = response.read().decode("utf-8")
        assert "Anthill / sim2d" in html
        assert "requestAnimationFrame" in html

        with urllib.request.urlopen(viewer.url + "state", timeout=2.0) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["width"] == 8.0
        assert payload["robots"][0]["name"] == "ant_0"
        assert payload["tasks"][0]["id"] == "t0"
        assert payload["paths"]["ant_0"][-1] == [4.0, 4.0]
    finally:
        viewer.stop()


def test_run_swarm_web_mode_starts_and_stops_viewer() -> None:
    cfg = RunConfig(
        agents=1,
        width=8.0,
        height=6.0,
        steps=20,
        seed=3,
        web=True,
        web_port=0,
        open_browser=False,
    )
    summary = run_swarm(cfg)
    assert summary["agents"] == 1
    assert summary["viewer_url"] is not None
    assert summary["viewer_url"].startswith("http://127.0.0.1:")
