"""LLM chat integration for the live web viewer.

The viewer stays dependency-free; this module only runs when the user starts
`anthill run --web --llm` and is responsible for building a provider client and
turning the current viewer state into a compact chat prompt.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any, Protocol

from anthill.queen.llm import OpenAICompatibleClient

ChatHandler = Callable[[str, dict[str, Any]], str]


class ChatClient(Protocol):
    """Minimal plain-chat client interface used by the viewer."""

    def chat(self, messages: list[dict[str, Any]]) -> str:
        """Return assistant text for a message list."""
        ...


SYSTEM_PROMPT = """You are the Anthill swarm operator assistant.
You can see the current sim2d state: robot poses, task goals/status, and run metrics.
Answer questions about what is happening, explain swarm behavior, and suggest next
actions. Be concise and concrete. If the user asks to move robots, explain the command
you would issue, but do not claim to have changed the simulation unless it actually did.
"""


def _normalize_base_url(provider: str, base_url: str | None) -> str | None:
    if base_url:
        url = base_url.rstrip("/")
        if provider == "ollama" and not url.endswith("/v1"):
            url += "/v1"
        return url
    if provider == "ollama":
        legacy = os.getenv("OLLAMA_BASE_URL")
        if legacy:
            return legacy.rstrip("/") + "/v1"
        return "http://localhost:11434/v1"
    return None


def make_llm_chat_handler(
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    client: ChatClient | None = None,
) -> ChatHandler:
    """Build a chat handler backed by an OpenAI-compatible LLM endpoint.

    Defaults to a local Ollama server (`http://localhost:11434/v1`). Override with
    `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `OLLAMA_BASE_URL`, or `LLM_API_KEY`.
    """
    provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    resolved_model = (
        model
        or os.getenv("LLM_MODEL")
        or ("gemma3:1b" if provider == "ollama" else "gpt-4o-mini")
    )
    resolved_base = _normalize_base_url(provider, base_url or os.getenv("LLM_BASE_URL"))
    resolved_key = (
        api_key
        or os.getenv("LLM_API_KEY")
        or ("ollama" if provider == "ollama" else os.getenv("OPENAI_API_KEY"))
    )
    chat_client: ChatClient = client or OpenAICompatibleClient(
        model=resolved_model,
        base_url=resolved_base,
        api_key=resolved_key,
    )

    def handler(message: str, state: dict[str, Any]) -> str:
        context = {
            "step": state.get("step"),
            "sim_time": state.get("sim_time"),
            "robots": state.get("robots", []),
            "tasks": state.get("tasks", []),
            "obstacles": {
                "circles": state.get("circles", []),
                "rects": state.get("rects", []),
            },
        }
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Current sim2d state (JSON):\n"
                    + json.dumps(context, sort_keys=True)
                    + "\n\nOperator message: "
                    + message
                ),
            },
        ]
        return chat_client.chat(messages)

    return handler


def get_llm_model(model: str | None = None) -> str:
    """Return the resolved LLM model name based on env vars."""
    provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    return (
        model
        or os.getenv("LLM_MODEL")
        or ("gemma3:1b" if provider == "ollama" else "gpt-4o-mini")
    )


__all__ = ["ChatClient", "ChatHandler", "SYSTEM_PROMPT", "get_llm_model", "make_llm_chat_handler"]
