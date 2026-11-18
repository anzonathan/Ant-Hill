"""Milestone 7 tests: LLMQueen validation, fallback, tool schemas, and adapter parsing."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Task
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.queen.llm import LLMQueen, OpenAICompatibleClient
from anthill.queen.mock import MockQueen
from anthill.queen.tools import get_queen_tool_schemas
from anthill.worlds.builder import make_empty_world


class _Backend:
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


def _snapshot_and_tasks() -> tuple[ColonySnapshot, list[Task]]:
    from anthill.core.colony import Colony

    world = make_empty_world(10.0, 10.0)
    colony = Colony(backend=_Backend(), trails=world.to_trails())
    colony.add_ant(make_kiwi_robot(), "ant_0", Pose(0.0, 0.0, 0.0))
    tasks = [Task(id="t0", goal=(5.0, 5.0)), Task(id="t1", goal=(8.0, 2.0))]
    return colony.snapshot(), tasks


class _FakeClient:
    def __init__(self, calls: Any) -> None:
        self.calls = calls

    def complete_with_tools(self, messages: Any, tools: Any) -> Any:
        return self.calls


def test_tool_schema_exposes_assign_task() -> None:
    schemas = get_queen_tool_schemas()
    assert schemas and schemas[0]["type"] == "function"
    function = schemas[0]["function"]
    assert function["name"] == "assign_task"
    assert "ant_name" in function["parameters"]["properties"]


def test_llm_queen_accepts_valid_tool_call() -> None:
    snapshot, tasks = _snapshot_and_tasks()
    client = _FakeClient(
        [{"name": "assign_task", "arguments": {"ant_name": "ant_0", "task_id": "t0"}}]
    )
    assignments = LLMQueen(client).plan(snapshot, tasks)
    assert len(assignments) == 1
    assert assignments[0].ant_name == "ant_0"
    assert assignments[0].task_id == "t0"
    assert assignments[0].target == (5.0, 5.0)


def test_llm_queen_falls_back_on_malformed_or_unknown_tool() -> None:
    snapshot, tasks = _snapshot_and_tasks()
    for calls in (
        [{"name": "explode", "arguments": {}}],
        [{"name": "assign_task", "arguments": {"ant_name": "ghost", "task_id": "t0"}}],
        "not-a-list",
        [],
    ):
        assignments = LLMQueen(_FakeClient(calls)).plan(snapshot, tasks)
        expected = MockQueen("nearest_free").plan(snapshot, tasks)
        assert [a.task_id for a in assignments] == [a.task_id for a in expected]


def test_llm_queen_falls_back_on_client_exception() -> None:
    class _Boom:
        def complete_with_tools(self, messages: Any, tools: Any) -> Any:
            raise RuntimeError("provider down")

    snapshot, tasks = _snapshot_and_tasks()
    assignments = LLMQueen(_Boom()).plan(snapshot, tasks)
    assert assignments and assignments[0].task_id == "t0"


def test_openai_compatible_client_parses_tool_calls() -> None:
    tool_call = SimpleNamespace(
        function=SimpleNamespace(
            name="assign_task",
            arguments='{"ant_name": "ant_0", "task_id": "t0"}',
        )
    )
    message = SimpleNamespace(tool_calls=[tool_call])
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)])

    class _Completions:
        def create(self, **kwargs: Any) -> Any:
            assert kwargs["tools"]
            return response

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=_Completions())
    )
    adapter = OpenAICompatibleClient(client=fake_client)
    calls = adapter.complete_with_tools([], get_queen_tool_schemas())
    assert calls == [
        {
            "name": "assign_task",
            "arguments": {"ant_name": "ant_0", "task_id": "t0"},
        }
    ]
