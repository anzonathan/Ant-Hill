"""Offline LLMQueen demo with a fake tool-calling client and MockQueen fallback.

Run:
    uv run python examples/llm_queen_demo.py

Swap `DemoClient` for the production adapter when you want a real model:

    from anthill.queen.llm import LLMQueen, OpenAICompatibleClient

    client = OpenAICompatibleClient(
        model="llama3.1",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
    )
    queen = LLMQueen(client)
"""

from __future__ import annotations

from typing import Any

from anthill import Colony, Task
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.queen.llm import LLMQueen
from anthill.worlds import make_empty_world


class DemoClient:
    """Fake LLM that always emits one valid `assign_task` tool call per idle ant."""

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        del messages, tools
        return [
            {"name": "assign_task", "arguments": {"ant_name": "ant_0", "task_id": "t0"}},
            {"name": "assign_task", "arguments": {"ant_name": "ant_1", "task_id": "t1"}},
        ]


class _InertBackend:
    def reset(self, world: Any, seed: int | None = None) -> None:
        pass

    def spawn(self, embodiment: Any, name: str, pose: Pose) -> None:
        pass

    def step(self, commands: Any, dt: float) -> None:
        pass

    def get_state(self, name: str) -> Any:
        raise NotImplementedError

    def get_observation(self, name: str) -> Any:
        raise NotImplementedError

    def check_collisions(self) -> list[Any]:
        return []

    def render(self) -> None:
        pass

    def close(self) -> None:
        pass


def main() -> None:
    world = make_empty_world(10.0, 10.0)
    colony = Colony(backend=_InertBackend(), trails=world.to_trails())
    embodiment = make_kiwi_robot()
    colony.add_ant(embodiment, "ant_0", Pose(1.0, 1.0, 0.0))
    colony.add_ant(embodiment, "ant_1", Pose(5.0, 1.0, 0.0))
    tasks = [Task(id="t0", goal=(8.0, 8.0)), Task(id="t1", goal=(2.0, 8.0))]

    assignments = LLMQueen(DemoClient()).plan(colony.snapshot(), tasks)
    for assignment in assignments:
        print(
            f"{assignment.ant_name} -> {assignment.task_id} "
            f"skill={assignment.skill_name} target={assignment.target}"
        )


if __name__ == "__main__":
    main()
