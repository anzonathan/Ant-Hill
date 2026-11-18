"""Interactive Matplotlib obstacle editor for drawing walls and placing obstacles."""

from __future__ import annotations

import math

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

from anthill.worlds.builder import add_random_obstacles, clear_obstacles
from anthill.worlds.grid import CircleObstacle, GridWorld, RectObstacle


def draw_world(world: GridWorld) -> GridWorld:
    """Open an interactive editor for `world` and return it modified in place.

    Controls:
        click + release (no drag) -> place a circular obstacle
        click + drag               -> draw a rectangular wall (bounding box)
        `r`                        -> add 5 random obstacles
        `c`                        -> clear all obstacles
        `q` or `Enter`             -> close editor and return the world
    """
    fig, ax = plt.subplots(figsize=(8, 6))
    press: dict[str, tuple[float, float] | None] = {"xy": None}

    def redraw() -> None:
        ax.clear()
        ax.set_xlim(0.0, world.width)
        ax.set_ylim(0.0, world.height)
        ax.set_aspect("equal")
        ax.grid(True, alpha=0.3)
        for r in world.rects:
            ax.add_patch(
                Rectangle(
                    (r.x_min, r.y_min),
                    r.x_max - r.x_min,
                    r.y_max - r.y_min,
                    facecolor="#3A4048",
                    edgecolor="#1A1D20",
                )
            )
        for c in world.circles:
            ax.add_patch(Circle((c.x, c.y), c.radius, facecolor="#4A525D", edgecolor="#1A1D20"))
        fig.canvas.draw_idle()

    def on_press(event: object) -> None:
        if event.inaxes is None or event.xdata is None or event.ydata is None:  # type: ignore[attr-defined]
            return
        press["xy"] = (float(event.xdata), float(event.ydata))  # type: ignore[attr-defined]

    def on_release(event: object) -> None:
        start = press.get("xy")
        if start is None or event.xdata is None or event.ydata is None:  # type: ignore[attr-defined]
            return
        x0, y0 = start
        x1, y1 = float(event.xdata), float(event.ydata)  # type: ignore[attr-defined]
        press["xy"] = None
        if math.hypot(x1 - x0, y1 - y0) < 0.15:
            world.circles.append(
                CircleObstacle(x=x0, y=y0, radius=0.3, name=f"circle_{len(world.circles)}")
            )
        else:
            world.rects.append(
                RectObstacle(
                    x_min=min(x0, x1),
                    y_min=min(y0, y1),
                    x_max=max(x0, x1),
                    y_max=max(y0, y1),
                    name=f"wall_{len(world.rects)}",
                )
            )
        redraw()

    def on_key(event: object) -> None:
        if event.key in ("q", "enter"):  # type: ignore[attr-defined]
            plt.close(fig)
        elif event.key == "c":  # type: ignore[attr-defined]
            clear_obstacles(world)
            redraw()
        elif event.key == "r":  # type: ignore[attr-defined]
            add_random_obstacles(world, n=5, seed=None)
            redraw()

    fig.canvas.mpl_connect("button_press_event", on_press)
    fig.canvas.mpl_connect("button_release_event", on_release)
    fig.canvas.mpl_connect("key_press_event", on_key)

    redraw()
    print("Click = circle, drag = wall, r = random, c = clear, q/Enter = done")
    plt.show(block=True)
    return world
