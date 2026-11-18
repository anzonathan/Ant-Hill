"""Pick and place manipulation skills."""

from __future__ import annotations

from typing import Any

from anthill.core.ant import Ant
from anthill.core.types import BodyCommand, Observation
from anthill.skills.navigate import NavigateSkill


class PickSkill:
    """Close the gripper and report success after a fixed number of control steps."""

    def __init__(self, grip_steps: int = 10) -> None:
        self.grip_steps = grip_steps
        self._steps = 0
        self._done = False
        self._success = False

    def start(self, ant: Ant, goal: Any) -> None:
        self._steps = 0
        self._done = False
        self._success = False

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        self._steps += 1
        if self._steps >= self.grip_steps:
            self._done = True
            self._success = True
        return BodyCommand(gripper=1.0)

    def done(self) -> bool:
        return self._done

    def success(self) -> bool:
        return self._success


class PlaceSkill:
    """Open the gripper and report success after a fixed number of control steps."""

    def __init__(self, release_steps: int = 10) -> None:
        self.release_steps = release_steps
        self._steps = 0
        self._done = False
        self._success = False

    def start(self, ant: Ant, goal: Any) -> None:
        self._steps = 0
        self._done = False
        self._success = False

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        self._steps += 1
        if self._steps >= self.release_steps:
            self._done = True
            self._success = True
        return BodyCommand(gripper=0.0)

    def done(self) -> bool:
        return self._done

    def success(self) -> bool:
        return self._success


class PickPlaceSkill:
    """Navigate to a pick pose, grasp, navigate to a place pose, and release."""

    def __init__(
        self,
        world: Any = None,
        planner: Any = None,
        footprint_radius: float | None = None,
        grip_steps: int = 10,
    ) -> None:
        self.world = world
        self.planner = planner
        self.footprint_radius = footprint_radius
        self.grip_steps = grip_steps
        self._nav = NavigateSkill(
            world=world,
            planner=planner,
            footprint_radius=footprint_radius,
        )
        self._phase = "go_pick"
        self._place: tuple[float, float] = (0.0, 0.0)
        self._phase_steps = 0
        self._done = False
        self._success = False

    def start(self, ant: Ant, goal: Any) -> None:
        pick, place = goal
        self._place = (float(place[0]), float(place[1]))
        self._phase = "go_pick"
        self._phase_steps = 0
        self._done = False
        self._success = False
        self._nav.start(ant, (float(pick[0]), float(pick[1])))

    def step(self, ant: Ant, obs: Observation) -> BodyCommand:
        if self._done:
            return BodyCommand()

        if self._phase == "go_pick":
            cmd = self._nav.step(ant, obs)
            if self._nav.done() and self._nav.success():
                self._phase = "grip"
                self._phase_steps = 0
            return cmd

        if self._phase == "grip":
            self._phase_steps += 1
            if self._phase_steps >= self.grip_steps:
                self._phase = "go_place"
                self._phase_steps = 0
                self._nav.start(ant, self._place)
            return BodyCommand(gripper=1.0)

        if self._phase == "go_place":
            cmd = self._nav.step(ant, obs)
            if self._nav.done() and self._nav.success():
                self._phase = "release"
                self._phase_steps = 0
            return cmd

        if self._phase == "release":
            self._phase_steps += 1
            if self._phase_steps >= self.grip_steps:
                self._done = True
                self._success = True
            return BodyCommand(gripper=0.0)

        return BodyCommand()

    def done(self) -> bool:
        return self._done

    def success(self) -> bool:
        return self._success
