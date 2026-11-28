"""Keyboard teleoperation: one key layout for the web app (2D) and the MuJoCo viewer.

Keys (both front ends):

    W / ↑        forward            S / ↓        backward
    A            left  (sideways)   D            right (sideways)
    Q / ←        turn left          E / →        turn right
    Shift        full speed (default is half speed)
    Space        stop

On a robot that cannot move sideways (differential drive), A / D turn instead.

A drive command is three fractions in [-1, 1] of the robot's top speed:
`forward` (vx), `left` (vy), `turn` (wz, counter-clockwise). Fractions keep recorded
missions independent of the embodiment's speed limits.

The web app reports which keys are *held*, so `keys_to_drive` maps a key set to a
command. The MuJoCo viewer (3.1) only reports key *presses*, so `PressTeleop` nudges the
command one step per press and Space resets it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from anthill.core.embodiment import Embodiment
from anthill.core.types import BodyCommand

SLOW = 0.5

_FORWARD = {"w", "arrowup"}
_BACKWARD = {"s", "arrowdown"}
_LEFT = {"a"}
_RIGHT = {"d"}
_TURN_LEFT = {"q", "arrowleft"}
_TURN_RIGHT = {"e", "arrowright"}
_FAST = {"shift"}

DRIVE_KEYS = _FORWARD | _BACKWARD | _LEFT | _RIGHT | _TURN_LEFT | _TURN_RIGHT | _FAST


@dataclass(frozen=True, slots=True)
class Drive:
    """Teleop command as fractions of top speed, each clipped to [-1, 1]."""

    forward: float = 0.0
    left: float = 0.0
    turn: float = 0.0

    @classmethod
    def clipped(cls, forward: float, left: float, turn: float) -> Drive:
        def clip(v: float) -> float:
            return max(-1.0, min(1.0, float(v)))

        return cls(clip(forward), clip(left), clip(turn))

    @property
    def is_stop(self) -> bool:
        return self.forward == 0.0 and self.left == 0.0 and self.turn == 0.0

    def as_args(self) -> dict[str, float]:
        return {"forward": self.forward, "left": self.left, "turn": self.turn}

    def to_command(self, embodiment: Embodiment) -> BodyCommand:
        """Scale to the embodiment's limits; sideways input turns non-holonomic robots."""
        left, turn = self.left, self.turn
        if not embodiment.is_holonomic:
            turn, left = max(-1.0, min(1.0, turn + left)), 0.0
        return BodyCommand(
            vx=self.forward * embodiment.max_linear_speed,
            vy=left * embodiment.max_linear_speed,
            wz=turn * embodiment.max_angular_speed,
        )


def keys_to_drive(keys: Iterable[str]) -> Drive:
    """Map held keys (browser `KeyboardEvent.key` names, any case) to a drive command."""
    held = {k.strip().lower() for k in keys}
    scale = 1.0 if held & _FAST else SLOW

    def axis(plus: set[str], minus: set[str]) -> float:
        return float(bool(held & plus)) - float(bool(held & minus))

    return Drive.clipped(
        axis(_FORWARD, _BACKWARD) * scale,
        axis(_LEFT, _RIGHT) * scale,
        axis(_TURN_LEFT, _TURN_RIGHT) * scale,
    )


# GLFW key codes, as passed to `mujoco.viewer.launch_passive(key_callback=...)`.
GLFW_SPACE, GLFW_TAB = 32, 258
GLFW_RIGHT, GLFW_LEFT, GLFW_DOWN, GLFW_UP = 262, 263, 264, 265


class PressTeleop:
    """Teleop for press-only key events (the MuJoCo viewer's `key_callback`).

    Each press moves the matching axis one `step` (default 0.25 of top speed); pressing
    the opposite key slows down again. Space stops. Tab or 1–9 picks the robot.
    """

    def __init__(self, robots: list[str], step: float = 0.25) -> None:
        if not robots:
            raise ValueError("PressTeleop needs at least one robot")
        self.robots = list(robots)
        self.step = step
        self.index = 0
        self.drive = Drive()

    @property
    def robot(self) -> str:
        return self.robots[self.index]

    def _nudge(self, forward: float = 0.0, left: float = 0.0, turn: float = 0.0) -> None:
        d = self.drive
        self.drive = Drive.clipped(
            d.forward + forward * self.step, d.left + left * self.step, d.turn + turn * self.step
        )

    def on_key(self, keycode: int) -> None:
        """Handle one key press. Unknown keys are ignored."""
        if keycode == GLFW_SPACE:
            self.drive = Drive()
        elif keycode == GLFW_TAB:
            self.index = (self.index + 1) % len(self.robots)
            self.drive = Drive()
        elif ord("1") <= keycode <= ord("9") and keycode - ord("1") < len(self.robots):
            self.index = keycode - ord("1")
            self.drive = Drive()
        elif keycode in (ord("W"), GLFW_UP):
            self._nudge(forward=1)
        elif keycode in (ord("S"), GLFW_DOWN):
            self._nudge(forward=-1)
        elif keycode == ord("A"):
            self._nudge(left=1)
        elif keycode == ord("D"):
            self._nudge(left=-1)
        elif keycode in (ord("Q"), GLFW_LEFT):
            self._nudge(turn=1)
        elif keycode in (ord("E"), GLFW_RIGHT):
            self._nudge(turn=-1)

    def commands(self, embodiments: dict[str, Embodiment]) -> dict[str, BodyCommand]:
        """Body commands for every robot: the selected one drives, the rest stand still."""
        return {
            name: self.drive.to_command(emb) if name == self.robot else BodyCommand()
            for name, emb in embodiments.items()
        }

    def status(self) -> str:
        d = self.drive
        return (
            f"{self.robot}: forward {d.forward:+.2f}  left {d.left:+.2f}  turn {d.turn:+.2f}"
        )


__all__ = ["DRIVE_KEYS", "Drive", "PressTeleop", "keys_to_drive"]
