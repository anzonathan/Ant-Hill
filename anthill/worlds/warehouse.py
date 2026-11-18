"""Warehouse world generator with aisles, racks, and staging zones."""

from __future__ import annotations

from anthill.worlds.grid import CircleObstacle, GridWorld, RectObstacle, WorldObject


def make_warehouse_world(
    width: float = 16.0,
    height: float = 12.0,
    resolution: float = 0.25,
) -> GridWorld:
    """Build a structured warehouse layout with parallel shelf racks and aisles."""
    rects = [
        RectObstacle(x_min=3.5, y_min=2.0, x_max=5.0, y_max=5.0, name="rack_a1"),
        RectObstacle(x_min=3.5, y_min=7.0, x_max=5.0, y_max=10.0, name="rack_a2"),
        RectObstacle(x_min=7.5, y_min=2.0, x_max=9.0, y_max=5.0, name="rack_b1"),
        RectObstacle(x_min=7.5, y_min=7.0, x_max=9.0, y_max=10.0, name="rack_b2"),
        RectObstacle(x_min=11.5, y_min=2.0, x_max=13.0, y_max=5.0, name="rack_c1"),
        RectObstacle(x_min=11.5, y_min=7.0, x_max=13.0, y_max=10.0, name="rack_c2"),
    ]
    circles = [
        CircleObstacle(x=2.0, y=6.0, radius=0.35, name="pillar_west"),
        CircleObstacle(x=14.2, y=6.0, radius=0.35, name="pillar_east"),
    ]
    objects = [
        WorldObject(id=" tote_1".strip(), x=2.8, y=3.5),
        WorldObject(id="tote_2", x=6.8, y=8.5),
        WorldObject(id="tote_3", x=10.8, y=3.5),
    ]
    return GridWorld(
        width=width,
        height=height,
        resolution=resolution,
        circles=circles,
        rects=rects,
        objects=objects,
    )
