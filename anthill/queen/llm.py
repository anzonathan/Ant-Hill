"""LLM-backed Queen orchestrator with tool validation and fallback (Milestone 7)."""

from __future__ import annotations

from typing import Any, Protocol

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task
from anthill.queen.mock import MockQueen


class LLMClient(Protocol):
    """Abstract provider-agnostic client interface for tool-calling LLMs."""

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Return a list of tool calls `[{"name": str, "arguments": dict}]`."""
        ...


class LLMQueen:
    """Orchestrator that calls an LLM via `LLMClient` with `MockQueen` fallback."""

    def __init__(
        self,
        client: LLMClient,
        fallback: MockQueen | None = None,
    ) -> None:
        self.client = client
        self.fallback = fallback or MockQueen(strategy="nearest_free")

    def plan(
        self,
        colony_snapshot: ColonySnapshot,
        tasks: list[Task],
    ) -> list[Assignment]:
        """Prompt LLM for tool calls, validate arguments, and fall back on malformed output."""
        raise NotImplementedError("TODO(Milestone 7): Implement LLMQueen.plan")
