"""Vision-Language-Action (VLA) / World Action Model (WAM) skill wrapper."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation

VLAPolicyFn = Callable[[Observation, str], BodyCommand]


class VLASkill:
    """Adapter wrapping a callable `policy(obs, instruction) -> BodyCommand` as a `Skill`.

    Allows learned VLA/WAM policies (e.g. OpenVLA, pi0, Octo) to run inside the
    fast loop alongside classical navigation and manipulation skills.
    """

    def __init__(self, policy: VLAPolicyFn, max_steps: int = 200) -> None:
        self.policy = policy
        self.max_steps = max_steps
        self.instruction: str = ""
        self._steps: int = 0
        self._done: bool = False
        self._success: bool = False

    def start(self, ant: Ant, goal: Any) -> None:
        """Initialize the VLA skill with a natural language instruction or goal."""
        self.instruction = str(goal) if goal is not None else ""
        self._steps = 0
        self._done = False
        self._success = False

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        """Query the wrapped VLA policy for the next `BodyCommand`."""
        if self._done:
            return BodyCommand()
        self._steps += 1
        cmd = self.policy(obs, self.instruction)
        if self._steps >= self.max_steps:
            self._done = True
            self._success = True
        return cmd

    def done(self) -> bool:
        """Return True once the policy episode reaches `max_steps` or terminates."""
        return self._done

    def success(self) -> bool:
        """Return True if the VLA policy completed without error."""
        return self._success
