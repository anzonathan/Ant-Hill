"""Saved environments: named maps (size, grid resolution, obstacles) to start sessions from.

Each environment is one JSON file in the environment folder (default `environments/`):

    {"name": "4 ft x 4 ft arena", "description": "...", "world": <world_to_dict(...)>}

A bare `world_to_dict` file (what the map editor's "Save map" downloads) also loads; its
name is taken from the file name. The id of an environment is its file stem
(`environments/arena-4ft.json` -> `arena-4ft`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from anthill.mission import slugify
from anthill.worlds.builder import world_from_dict, world_to_dict
from anthill.worlds.grid import GridWorld

DEFAULT_ENVIRONMENT_DIR = "environments"


def _read(path: Path) -> tuple[str, str, GridWorld]:
    try:
        data = json.loads(path.read_text())
        raw = data["world"] if isinstance(data, dict) and "world" in data else data
        world = world_from_dict(raw)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"environment '{path.stem}' is not a valid map file: {exc}") from exc
    name = str(data.get("name") or path.stem) if isinstance(data, dict) else path.stem
    description = str(data.get("description") or "") if isinstance(data, dict) else ""
    return name, description, world


def resolve_environment(directory: str | Path, env_id: str) -> Path:
    """Path of environment `env_id` inside `directory`; rejects anything outside it."""
    folder = Path(directory).resolve()
    path = (folder / f"{env_id}.json").resolve()
    if path.parent != folder:
        raise ValueError(f"invalid environment '{env_id}'")
    if not path.is_file():
        raise ValueError(f"environment '{env_id}' not found in {folder}")
    return path


def load_environment(directory: str | Path, env_id: str) -> GridWorld:
    return _read(resolve_environment(directory, env_id))[2]


def list_environments(directory: str | Path) -> list[dict[str, Any]]:
    """Summaries of the environments in `directory`, sorted by name."""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in folder.glob("*.json"):
        try:
            name, description, world = _read(path)
        except ValueError:
            continue
        items.append(
            {
                "id": path.stem,
                "name": name,
                "description": description,
                "width": world.width,
                "height": world.height,
                "resolution": world.resolution,
                "obstacles": len(world.circles) + len(world.rects),
            }
        )
    return sorted(items, key=lambda e: e["name"].lower())


def save_environment(
    directory: str | Path,
    name: str,
    world: GridWorld,
    description: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Write `world` as environment `name`; returns its summary. Refuses to overwrite."""
    name = name.strip()
    if not name:
        raise ValueError("give the environment a name")
    env_id = slugify(name)
    if not env_id:
        raise ValueError(f"cannot make a file name from '{name}'")
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{env_id}.json"
    if path.exists() and not overwrite:
        raise ValueError(f"an environment called '{env_id}' already exists")
    payload = {"name": name, "description": description.strip(), "world": world_to_dict(world)}
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return next(e for e in list_environments(folder) if e["id"] == env_id)


__all__ = [
    "DEFAULT_ENVIRONMENT_DIR",
    "list_environments",
    "load_environment",
    "resolve_environment",
    "save_environment",
]
