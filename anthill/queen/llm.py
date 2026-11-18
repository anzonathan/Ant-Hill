"""LLM-backed Queen orchestrator with tool validation and fallback (Milestone 7)."""

from __future__ import annotations

import json
import time
from typing import Any, Protocol

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task
from anthill.llm_log import LLMCallLog, estimate_tokens, messages_text, new_call_id
from anthill.queen.mock import MockQueen
from anthill.queen.tools import get_queen_tool_schemas, tool_calls_to_assignments


class LLMClient(Protocol):
    """Abstract provider-agnostic client interface for tool-calling LLMs."""

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Return a list of tool calls `[{"name": str, "arguments": dict}]`."""
        ...


class OpenAICompatibleClient:
    """OpenAI/Ollama-compatible tool-calling client using the `openai` package."""

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.0,
        client: Any = None,
        seed: int | None = None,
        log: LLMCallLog | None = None,
    ) -> None:
        self.model = model
        self.base_url = base_url
        self.api_key = api_key
        self.temperature = temperature
        self.seed = seed
        self.log = log
        self.last_call_id: str | None = None
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - broken environment
            raise ImportError(
                "LLM support requires the 'openai' package (a core Anthill dependency). "
                "Reinstall with: uv sync"
            ) from exc
        kwargs: dict[str, Any] = {}
        if self.base_url is not None:
            kwargs["base_url"] = self.base_url
        if self.api_key is not None:
            kwargs["api_key"] = self.api_key
        return OpenAI(**kwargs)

    def chat(self, messages: list[dict[str, Any]]) -> str:
        """Send a plain chat conversation and return the assistant text."""
        client = self._get_client()
        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
        )
        content = response.choices[0].message.content
        return content if isinstance(content, str) else ""

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Call the provider and normalize tool calls to Anthill's dict format."""
        client = self._get_client()
        call_id = new_call_id()
        self.last_call_id = call_id
        params: dict[str, Any] = {"temperature": self.temperature, "tool_choice": "auto"}
        if self.seed is not None:
            params["seed"] = self.seed
        t0 = time.perf_counter()
        message: Any = None
        error: str | None = None
        usage: Any = None
        try:
            response = client.chat.completions.create(
                model=self.model, messages=messages, tools=tools, **params
            )
            usage = getattr(response, "usage", None)
            message = response.choices[0].message
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            if self.log is not None:
                content = getattr(message, "content", None) or ""
                extra = getattr(message, "model_extra", None) or {}
                reasoning = (
                    getattr(message, "reasoning", None)
                    or getattr(message, "reasoning_content", None)
                    or extra.get("reasoning")
                    or extra.get("reasoning_content")
                    or ""
                )
                raw_calls = [
                    {
                        "id": getattr(c, "id", None),
                        "name": c.function.name,
                        "arguments": c.function.arguments,
                    }
                    for c in (getattr(message, "tool_calls", None) or [])
                ]
                if usage is not None and getattr(usage, "prompt_tokens", None) is not None:
                    usage_rec = {
                        "tokens_in": int(usage.prompt_tokens or 0),
                        "tokens_out": int(getattr(usage, "completion_tokens", 0) or 0),
                        "source": "provider",
                    }
                else:
                    out_text = content + str(reasoning) + json.dumps(raw_calls)
                    usage_rec = {
                        "tokens_in": estimate_tokens(messages_text(messages)),
                        "tokens_out": estimate_tokens(out_text),
                        "source": "estimate",
                    }
                self.log.write(
                    "llm_call",
                    call_id=call_id,
                    turn_id=None,
                    source="queen",
                    round=1,
                    model=self.model,
                    params={
                        **params,
                        "stream": False,
                        "tools": [t.get("function", {}).get("name") for t in tools],
                    },
                    messages=messages,
                    response={"content": content, "reasoning": reasoning, "tool_calls": raw_calls},
                    usage=usage_rec,
                    latency_s=time.perf_counter() - t0,
                    ttft_s=None,
                    reprompt=False,
                    tools_disabled_retry=False,
                    agent_ids=[],
                    error=error,
                )

        tool_calls = getattr(message, "tool_calls", None) or []
        calls: list[dict[str, Any]] = []
        for call in tool_calls:
            function = call.function
            arguments = function.arguments
            if isinstance(arguments, str):
                try:
                    parsed = json.loads(arguments)
                except json.JSONDecodeError:
                    parsed = arguments
            else:
                parsed = arguments
            calls.append({"name": function.name, "arguments": parsed})
        return calls


OpenAILLMClient = OpenAICompatibleClient
OllamaLLMClient = OpenAICompatibleClient


def _task_to_dict(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "kind": task.kind.value,
        "goal": list(task.goal),
        "pick_pose": list(task.pick_pose) if task.pick_pose is not None else None,
        "place_pose": list(task.place_pose) if task.place_pose is not None else None,
        "instruction": task.instruction,
        "priority": task.priority,
        "status": task.status.value,
    }


def _build_messages(
    colony_snapshot: ColonySnapshot,
    tasks: list[Task],
) -> list[dict[str, Any]]:
    ants = {
        name: {
            "pose": [state.pose.x, state.pose.y, state.pose.theta],
            "idle": name in colony_snapshot.idle_ants,
            "current_task_id": colony_snapshot.active_assignments.get(name),
        }
        for name, state in colony_snapshot.ant_states.items()
    }
    context = {
        "step": colony_snapshot.step,
        "sim_time": colony_snapshot.sim_time,
        "ants": ants,
        "idle_ants": list(colony_snapshot.idle_ants),
        "tasks": [_task_to_dict(task) for task in tasks],
        "claims": colony_snapshot.trails.claims,
    }
    system = (
        "You are the Anthill Queen, coordinating a robot swarm. Use the assign_task "
        "tool to assign each pending unclaimed task to an idle ant. Never assign an "
        "ant that is not idle and never assign a task that is already claimed. "
        "Respond only with tool calls."
    )
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": "Current colony state (JSON):\n"
            + json.dumps(context, sort_keys=True),
        },
    ]


class LLMQueen:
    """Orchestrator that calls an LLM via `LLMClient` with `MockQueen` fallback."""

    def __init__(
        self,
        client: LLMClient,
        fallback: MockQueen | None = None,
        log: LLMCallLog | None = None,
    ) -> None:
        self.client = client
        self.fallback = fallback or MockQueen(strategy="nearest_free")
        self.log = log if log is not None else getattr(client, "log", None)

    def _log_plan(self, **fields: Any) -> None:
        if self.log is not None:
            self.log.write(
                "queen_plan", call_id=getattr(self.client, "last_call_id", None), **fields
            )

    def plan(
        self,
        colony_snapshot: ColonySnapshot,
        tasks: list[Task],
    ) -> list[Assignment]:
        """Prompt LLM for tool calls, validate arguments, and fall back on malformed output."""
        messages = _build_messages(colony_snapshot, tasks)
        try:
            tool_calls = self.client.complete_with_tools(
                messages,
                get_queen_tool_schemas(),
            )
        except Exception as exc:  # noqa: BLE001 - provider errors fall back to heuristics
            self._log_plan(
                tool_calls=[],
                valid_assignments=0,
                validation_errors=[],
                fallback=True,
                error=str(exc),
            )
            return self.fallback.plan(colony_snapshot, tasks)

        if not isinstance(tool_calls, list) or not tool_calls:
            self._log_plan(
                tool_calls=tool_calls if isinstance(tool_calls, list) else [],
                valid_assignments=0,
                validation_errors=["no tool calls"],
                fallback=True,
                error=None,
            )
            return self.fallback.plan(colony_snapshot, tasks)

        assignments, errors = tool_calls_to_assignments(
            tool_calls,
            colony_snapshot,
            tasks,
        )
        fallback = bool(errors) or not assignments
        self._log_plan(
            tool_calls=tool_calls,
            valid_assignments=len(assignments),
            validation_errors=[str(e) for e in errors],
            fallback=fallback,
            error=None,
        )
        if fallback:
            return self.fallback.plan(colony_snapshot, tasks)
        return assignments


__all__ = [
    "LLMClient",
    "LLMQueen",
    "OllamaLLMClient",
    "OpenAICompatibleClient",
    "OpenAILLMClient",
]
