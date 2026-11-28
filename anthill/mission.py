"""Missions: a saved, replayable simulation session.

A mission does not store frames. The simulation is deterministic for a given world,
robot setup, and seed, so a mission stores only

* the session setup (`SessionConfig`: world map, robot count, embodiment, seed, ...),
* every command that changed the simulation, with the step it was applied at, and
* named checkpoints (steps worth coming back to).

Replaying a mission re-runs the simulation from step 0 and applies each recorded
command at its step, which reproduces the original run exactly. Jumping to any step
("go to checkpoint") re-simulates up to that step.

Mission files are JSON (`missions/<slug>.json` by default):

    {
      "format": "anthill-mission", "version": 1,
      "name": "...", "saved_at": "2026-11-18T10:00:00+00:00", "run_id": "...",
      "config": {"agents": 4, "embodiment": "point", "seed": 42, "goal_tol": 0.15,
                 "collision_mode": "slide", "world": {...}},
      "commands": [{"step": 812, "name": "move_robot", "args": {...}, "source": "chat"}],
      "checkpoints": [{"id": 1, "step": 400, "sim_time": 8.0, "label": "before detour"}],
      "end_step": 2400
    }
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FORMAT = "anthill-mission"
VERSION = 1
DEFAULT_MISSION_DIR = "missions"


@dataclass
class SessionConfig:
    """Everything needed to rebuild a session's step 0."""

    world: dict[str, Any]
    agents: int = 4
    embodiment: str = "point"
    seed: int = 42
    goal_tol: float = 0.15
    collision_mode: str = "slide"
    # "sim2d" (kinematic, fast) or "mujoco" (3D physics). Older missions omit it.
    backend: str = "sim2d"
    # backend "real": one bridge address ("host" or "host:port") per physical robot.
    robots: list[str] = field(default_factory=list)
    # backend "real": per-robot calibration keyed by "host:port" (see calibration.json).
    calibration: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionConfig:
        try:
            return cls(
                world=dict(data["world"]),
                agents=int(data.get("agents", 4)),
                embodiment=str(data.get("embodiment", "point")),
                seed=int(data.get("seed", 42)),
                goal_tol=float(data.get("goal_tol", 0.15)),
                collision_mode=str(data.get("collision_mode", "slide")),
                backend=str(data.get("backend", "sim2d")),
                robots=[str(r) for r in data.get("robots", [])],
                calibration={str(k): dict(v) for k, v in data.get("calibration", {}).items()},
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"malformed session config: {exc}") from exc


@dataclass
class RecordedCommand:
    step: int
    name: str
    args: dict[str, Any]
    source: str = "chat"


@dataclass
class Checkpoint:
    id: int
    step: int
    sim_time: float
    label: str


@dataclass
class Mission:
    """A session recording: setup + commands + checkpoints."""

    name: str
    config: SessionConfig
    commands: list[RecordedCommand] = field(default_factory=list)
    checkpoints: list[Checkpoint] = field(default_factory=list)
    end_step: int = 0
    run_id: str | None = None
    saved_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "name": self.name,
            "saved_at": self.saved_at,
            "run_id": self.run_id,
            "config": self.config.to_dict(),
            "commands": [asdict(c) for c in self.commands],
            "checkpoints": [asdict(c) for c in self.checkpoints],
            "end_step": self.end_step,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Mission:
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError("not an Anthill mission file")
        if int(data.get("version", 0)) > VERSION:
            raise ValueError(f"mission version {data.get('version')} is newer than {VERSION}")
        try:
            commands = sorted(
                (
                    RecordedCommand(
                        step=int(c["step"]),
                        name=str(c["name"]),
                        args=dict(c.get("args", {})),
                        source=str(c.get("source", "chat")),
                    )
                    for c in data.get("commands", [])
                ),
                key=lambda c: c.step,
            )
            checkpoints = sorted(
                (
                    Checkpoint(
                        id=int(c["id"]),
                        step=int(c["step"]),
                        sim_time=float(c.get("sim_time", 0.0)),
                        label=str(c.get("label", "")),
                    )
                    for c in data.get("checkpoints", [])
                ),
                key=lambda c: c.step,
            )
            last_step = max([c.step for c in commands] + [c.step for c in checkpoints] + [0])
            return cls(
                name=str(data.get("name") or "Untitled mission"),
                config=SessionConfig.from_dict(data["config"]),
                commands=commands,
                checkpoints=checkpoints,
                end_step=max(int(data.get("end_step", 0)), last_step),
                run_id=data.get("run_id"),
                saved_at=data.get("saved_at"),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"malformed mission: {exc}") from exc

    def save(self, directory: str | Path) -> Path:
        """Write `<directory>/<slug>.json` (overwriting a mission with the same name)."""
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        self.saved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        path = folder / f"{slugify(self.name)}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(path)
        return path


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or "mission"


def load_mission(path: str | Path) -> Mission:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read mission {path}: {exc}") from exc
    return Mission.from_dict(data)


def list_missions(directory: str | Path) -> list[dict[str, Any]]:
    """Summaries of the mission files in `directory`, newest first."""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in folder.glob("*.json"):
        try:
            mission = load_mission(path)
        except ValueError:
            continue
        items.append(
            {
                "file": path.name,
                "name": mission.name,
                "saved_at": mission.saved_at,
                "agents": mission.config.agents,
                "embodiment": mission.config.embodiment,
                "seed": mission.config.seed,
                "end_step": mission.end_step,
                "commands": len(mission.commands),
                "checkpoints": len(mission.checkpoints),
            }
        )
    items.sort(key=lambda m: m["saved_at"] or "", reverse=True)
    return items


def resolve_mission_file(directory: str | Path, file: str) -> Path:
    """Path of mission `file` inside `directory`; rejects anything outside it."""
    folder = Path(directory).resolve()
    path = (folder / file).resolve()
    if path.parent != folder or path.suffix != ".json":
        raise ValueError(f"invalid mission file '{file}'")
    if not path.is_file():
        raise ValueError(f"mission '{file}' not found")
    return path


__all__ = [
    "Checkpoint",
    "DEFAULT_MISSION_DIR",
    "Mission",
    "RecordedCommand",
    "SessionConfig",
    "list_missions",
    "load_mission",
    "resolve_mission_file",
    "slugify",
]
