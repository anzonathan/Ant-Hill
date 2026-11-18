"""World builders: empty rooms, walls, random obstacles, and JSON persistence."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from anthill.worlds.grid import CircleObstacle, GridWorld, RectObstacle


def make_empty_world(
    width: float = 12.0,
    height: float = 8.0,
    resolution: float = 0.25,
) -> GridWorld:
    """Create an empty bounded world with no obstacles."""
    return GridWorld(width=width, height=height, resolution=resolution)


def clear_obstacles(world: GridWorld) -> GridWorld:
    """Remove all circular and rectangular obstacles from `world` in place."""
    world.circles.clear()
    world.rects.clear()
    return world


def add_wall(
    world: GridWorld,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    thickness: float = 0.2,
    name: str | None = None,
) -> RectObstacle:
    """Add an axis-aligned (or bbox) wall obstacle spanning points `(x0, y0) -> (x1, y1)`.

    Horizontal and vertical segments become thin rectangular walls. Diagonal segments
    are rasterized as their axis-aligned bounding box.
    """
    if abs(y1 - y0) < 1e-6:
        x_min = min(x0, x1)
        x_max = max(x0, x1)
        rect = RectObstacle(
            x_min=x_min,
            y_min=y0 - thickness / 2.0,
            x_max=x_max,
            y_max=y0 + thickness / 2.0,
            name=name or f"wall_{len(world.rects)}",
        )
    elif abs(x1 - x0) < 1e-6:
        y_min = min(y0, y1)
        y_max = max(y0, y1)
        rect = RectObstacle(
            x_min=x0 - thickness / 2.0,
            y_min=y_min,
            x_max=x0 + thickness / 2.0,
            y_max=y_max,
            name=name or f"wall_{len(world.rects)}",
        )
    else:
        rect = RectObstacle(
            x_min=min(x0, x1),
            y_min=min(y0, y1),
            x_max=max(x0, x1),
            y_max=max(y0, y1),
            name=name or f"wall_{len(world.rects)}",
        )

    rect = RectObstacle(
        x_min=max(0.0, rect.x_min),
        y_min=max(0.0, rect.y_min),
        x_max=min(world.width, rect.x_max),
        y_max=min(world.height, rect.y_max),
        name=rect.name,
    )
    world.rects.append(rect)
    return rect


def add_random_obstacles(
    world: GridWorld,
    n: int = 6,
    seed: int | None = None,
    min_size: float = 0.3,
    max_size: float = 1.0,
    margin: float = 0.3,
) -> GridWorld:
    """Populate `world` with `n` randomly placed, non-overlapping obstacles."""
    rng = np.random.default_rng(seed)
    placed = 0
    attempts = 0
    max_attempts = n * 200
    while placed < n and attempts < max_attempts:
        attempts += 1
        if rng.random() < 0.5:
            radius = rng.uniform(min_size / 2.0, max_size / 2.0)
            x = rng.uniform(margin + radius, world.width - margin - radius)
            y = rng.uniform(margin + radius, world.height - margin - radius)
            if any(
                math.hypot(x - c.x, y - c.y) < radius + c.radius + margin
                for c in world.circles
            ):
                continue
            world.circles.append(
                CircleObstacle(x=x, y=y, radius=radius, name=f"circle_{len(world.circles)}")
            )
            placed += 1
        else:
            w = rng.uniform(min_size, max_size)
            h = rng.uniform(min_size, max_size)
            x = rng.uniform(margin, world.width - margin - w)
            y = rng.uniform(margin, world.height - margin - h)
            if any(
                not (
                    x > r.x_max + margin
                    or x + w < r.x_min - margin
                    or y > r.y_max + margin
                    or y + h < r.y_min - margin
                )
                for r in world.rects
            ):
                continue
            world.rects.append(
                RectObstacle(
                    x_min=x,
                    y_min=y,
                    x_max=x + w,
                    y_max=y + h,
                    name=f"rect_{len(world.rects)}",
                )
            )
            placed += 1
    return world


def world_to_dict(world: GridWorld) -> dict:
    """Serialize a `GridWorld` to a JSON-serializable dict."""
    return {
        "width": world.width,
        "height": world.height,
        "resolution": world.resolution,
        "circles": [
            {"x": c.x, "y": c.y, "radius": c.radius, "name": c.name} for c in world.circles
        ],
        "rects": [
            {
                "x_min": r.x_min,
                "y_min": r.y_min,
                "x_max": r.x_max,
                "y_max": r.y_max,
                "name": r.name,
            }
            for r in world.rects
        ],
    }


def world_from_dict(data: dict) -> GridWorld:
    """Deserialize a `GridWorld` from a dict produced by `world_to_dict`."""
    return GridWorld(
        width=float(data["width"]),
        height=float(data["height"]),
        resolution=float(data.get("resolution", 0.25)),
        circles=[
            CircleObstacle(x=c["x"], y=c["y"], radius=c["radius"], name=c["name"])
            for c in data.get("circles", [])
        ],
        rects=[
            RectObstacle(
                x_min=r["x_min"],
                y_min=r["y_min"],
                x_max=r["x_max"],
                y_max=r["y_max"],
                name=r["name"],
            )
            for r in data.get("rects", [])
        ],
    )


def save_world(world: GridWorld, path: str | Path) -> Path:
    """Serialize `world` to a JSON file and return the written path."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(world_to_dict(world), indent=2))
    return out


def load_world(path: str | Path) -> GridWorld:
    """Load a `GridWorld` from a JSON file written by `save_world`."""
    data = json.loads(Path(path).read_text())
    return world_from_dict(data)
