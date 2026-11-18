"""JSONL log of every LLM call, written at the LLM client boundary.

One JSON object per line. Every record carries `run_id`, `record`, and `ts` (Unix time),
so the file joins with other per-run logs on `run_id`.

Record types:

`llm_call`: one request/response round trip.
    call_id, turn_id, source ("operator" | "queen"), round, model, params
    (temperature, seed, stream, tool names), messages (the full prompt), response
    (content, reasoning/chain of thought, raw tool calls), usage (tokens_in,
    tokens_out, source "provider" | "estimate"), latency_s, ttft_s,
    reprompt (this round re-asks the model after a failed or invalid tool call),
    tools_disabled_retry (tools were dropped because the model rejected them),
    agent_ids (robots named in its tool calls), error. Task IDs created by a call
    are on its `tool_result` records.

`tool_result`: one parsed tool call.
    call_id, turn_id, tool_call_id, name, arguments_raw, args, parse_ok,
    schema_valid, schema_errors, executed, ok, detail, task_id, agent_ids.

`queen_plan`: one LLMQueen planning step.
    call_id, tool_calls, valid_assignments, validation_errors, fallback, error.

Summarize or sample a log with `anthill logs summary|sample PATH`.
"""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_LOG_DIR = Path("logs") / "llm"


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def new_call_id() -> str:
    return uuid.uuid4().hex


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 characters per token) when the provider reports none."""
    return max(0, round(len(text) / 4))


def messages_text(messages: Iterable[dict[str, Any]]) -> str:
    parts: list[str] = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            parts.append(content)
        for call in m.get("tool_calls") or []:
            fn = call.get("function") or {}
            parts.append(str(fn.get("name", "")) + str(fn.get("arguments", "")))
    return "\n".join(parts)


class LLMCallLog:
    """Thread-safe append-only JSONL writer for one run."""

    def __init__(self, path: str | Path, run_id: str | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or new_run_id()
        self._lock = threading.Lock()

    @classmethod
    def for_run(
        cls, run_id: str | None = None, log_dir: str | Path = DEFAULT_LOG_DIR
    ) -> LLMCallLog:
        """Create a log at `<log_dir>/<YYYYmmdd-HHMMSS>_<run_id>.jsonl`."""
        rid = run_id or new_run_id()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return cls(Path(log_dir) / f"{stamp}_{rid}.jsonl", rid)

    def write(self, record: str, **fields: Any) -> None:
        entry = {"run_id": self.run_id, "record": record, "ts": time.time(), **fields}
        line = json.dumps(entry, default=str, ensure_ascii=False)
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


# -- reading -----------------------------------------------------------------


def read_log(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate token use, latency, tool-call validity, and re-prompts."""
    calls = [r for r in records if r.get("record") == "llm_call"]
    tools = [r for r in records if r.get("record") == "tool_result"]
    plans = [r for r in records if r.get("record") == "queen_plan"]
    latencies = [float(c.get("latency_s") or 0.0) for c in calls]
    tokens_in = sum(int((c.get("usage") or {}).get("tokens_in") or 0) for c in calls)
    tokens_out = sum(int((c.get("usage") or {}).get("tokens_out") or 0) for c in calls)
    estimated = sum(1 for c in calls if (c.get("usage") or {}).get("source") == "estimate")
    return {
        "runs": sorted({str(r.get("run_id")) for r in records}),
        "models": sorted({str(c.get("model")) for c in calls}),
        "llm_calls": len(calls),
        "chat_turns": len({c.get("turn_id") for c in calls if c.get("turn_id")}),
        "calls_with_reasoning": sum(
            1 for c in calls if ((c.get("response") or {}).get("reasoning") or "").strip()
        ),
        "errors": sum(1 for c in calls if c.get("error")),
        "reprompts": sum(1 for c in calls if c.get("reprompt")),
        "tools_disabled_retries": sum(1 for c in calls if c.get("tools_disabled_retry")),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "tokens_total": tokens_in + tokens_out,
        "calls_with_estimated_tokens": estimated,
        "latency_s": {
            "mean": sum(latencies) / len(latencies) if latencies else 0.0,
            "p50": _pct(latencies, 0.5),
            "p95": _pct(latencies, 0.95),
            "max": max(latencies) if latencies else 0.0,
        },
        "tool_calls": len(tools),
        "tool_parse_failures": sum(1 for t in tools if not t.get("parse_ok", True)),
        "tool_schema_failures": sum(1 for t in tools if not t.get("schema_valid", True)),
        "tool_execution_failures": sum(1 for t in tools if t.get("executed") and not t.get("ok")),
        "tool_successes": sum(1 for t in tools if t.get("ok")),
        "queen_plans": len(plans),
        "queen_fallbacks": sum(1 for p in plans if p.get("fallback")),
    }


def sample_reasoning(
    records: list[dict[str, Any]], n: int = 50, seed: int = 0
) -> list[dict[str, Any]]:
    """Random sample of `llm_call` records for manual reasoning review (reproducible)."""
    calls = [r for r in records if r.get("record") == "llm_call"]
    with_reasoning = [
        c for c in calls if ((c.get("response") or {}).get("reasoning") or "").strip()
    ]
    pool = with_reasoning if len(with_reasoning) >= n else calls
    rng = random.Random(seed)
    picked = rng.sample(pool, min(n, len(pool)))
    return sorted(picked, key=lambda c: float(c.get("ts") or 0.0))


def render_review_markdown(sample: list[dict[str, Any]], records: list[dict[str, Any]]) -> str:
    """Markdown sheet for manually reviewing sampled reasoning logs."""
    tool_results: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        if r.get("record") == "tool_result":
            tool_results.setdefault(str(r.get("call_id")), []).append(r)

    lines = [
        "# LLM reasoning review",
        "",
        f"{len(sample)} sampled calls. For each, score the reasoning and note issues.",
        "",
    ]
    for i, c in enumerate(sample, 1):
        resp = c.get("response") or {}
        usage = c.get("usage") or {}
        user_msgs = [m for m in c.get("messages") or [] if m.get("role") == "user"]
        prompt = user_msgs[-1].get("content", "") if user_msgs else ""
        lines += [
            f"## {i}. call `{c.get('call_id')}`",
            "",
            f"- run `{c.get('run_id')}` · turn `{c.get('turn_id')}` · round {c.get('round')} · "
            f"model `{c.get('model')}`",
            f"- tokens in/out: {usage.get('tokens_in')}/{usage.get('tokens_out')} "
            f"({usage.get('source')}) · latency {float(c.get('latency_s') or 0):.2f} s"
            f" · re-prompt: {bool(c.get('reprompt'))}",
            f"- agents: {', '.join(c.get('agent_ids') or []) or '-'}",
            "",
            "**Prompt (last user message)**",
            "",
            "```text",
            str(prompt).strip(),
            "```",
            "",
            "**Reasoning**",
            "",
            "```text",
            str(resp.get("reasoning") or "(none)").strip(),
            "```",
            "",
            "**Response**",
            "",
            "```text",
            str(resp.get("content") or "(none)").strip(),
            "```",
            "",
        ]
        results = tool_results.get(str(c.get("call_id")), [])
        if results:
            lines += ["**Tool calls**", ""]
            for t in results:
                status = "ok" if t.get("ok") else "failed"
                lines.append(
                    f"- `{t.get('name')}` {json.dumps(t.get('args'))} → {status}: {t.get('detail')}"
                )
            lines.append("")
        lines += [
            "**Review**",
            "",
            "- Reasoning sound? (yes / partly / no):",
            "- Action matched intent? (yes / partly / no / n/a):",
            "- Notes:",
            "",
        ]
    return "\n".join(lines)


__all__ = [
    "DEFAULT_LOG_DIR",
    "LLMCallLog",
    "estimate_tokens",
    "messages_text",
    "new_call_id",
    "new_run_id",
    "read_log",
    "render_review_markdown",
    "sample_reasoning",
    "summarize",
]
