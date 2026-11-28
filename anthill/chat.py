"""LLM chat for the web app: turns natural-language chat into robot actions.

How the translation works:

1. The browser posts a chat message to `POST /api/chat/stream`.
2. `OperatorAgent.stream` sends the message plus a JSON snapshot of the live sim
   (robot poses, goals, obstacles, world size) to an OpenAI-compatible LLM, together
   with the tool schemas in `OPERATOR_TOOLS` (`move_robot`, `stop_robot`).
3. The model answers with text and/or tool calls. Each tool call is handed to an
   `execute(name, args)` callback, which `SimHub` queues for the simulation loop.
4. The simulation loop (`anthill.run`) validates the call against the real world
   (robot exists, target in bounds and collision-free, A* path exists), re-plans the
   robot's `NavigateSkill`, and returns a result.
5. Tool results go back to the model so it can confirm or explain a failure.

Everything is streamed to the browser as small JSON events, so reasoning
("chain of thought"), reply text, and tool-call progress all appear as they happen.

Event types yielded by `OperatorAgent.stream`:

    {"type": "reasoning", "delta": str}
    {"type": "content", "delta": str}
    {"type": "tool", "id": str, "name": str, "args": dict,
     "status": "running" | "complete" | "error", "detail": str}
    {"type": "notice", "message": str}
    {"type": "error", "message": str}
    {"type": "done"}
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Iterator
from typing import Any, Protocol

from anthill.llm_log import LLMCallLog, estimate_tokens, messages_text, new_call_id

ExecuteFn = Callable[[str, dict[str, Any]], dict[str, Any]]
Event = dict[str, Any]

MAX_TOOL_ROUNDS = 4
MAX_HISTORY_TURNS = 12

OPERATOR_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "move_robot",
            "description": (
                "Send one robot to a target point. The simulator plans a collision-free "
                "path with A*. Call once per robot to move several robots."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "robot": {"type": "string", "description": "Robot name, e.g. ant_0."},
                    "x": {"type": "number", "description": "Target x in meters."},
                    "y": {"type": "number", "description": "Target y in meters."},
                },
                "required": ["robot", "x", "y"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_robot",
            "description": (
                "Stop a robot and cancel its current goal. Use robot='all' to stop every robot."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "robot": {"type": "string", "description": "Robot name, or 'all'."},
                },
                "required": ["robot"],
                "additionalProperties": False,
            },
        },
    },
]

SYSTEM_PROMPT = """You are the Anthill swarm operator. You control robots in a 2D simulation.

Coordinates are meters. The origin (0, 0) is the bottom-left corner; x grows to the right,
y grows upward. The world size, obstacles (circles and axis-aligned rectangles), robot poses,
and goals are in the JSON snapshot sent with each message.

To act, call the tools: move_robot to send a robot somewhere, stop_robot to halt it.
To move several robots, make all the tool calls together in one reply.
Pick targets inside the world and away from obstacles. (0, 0) is the bottom-left
corner, not the center: the center is world.center and the four corners are
world.corners in the snapshot ("left corners" means bottom_left and top_left). Targets
at a corner or wall are moved to the nearest reachable point for you. When sending
several robots to the same place, give each robot its own point about 0.6 m apart
(for example around the center: center, center + (0.6, 0), center - (0.6, 0),
center + (0, 0.6)). If a failed call names a nearest free point, call the tool again
with it; do not just describe it.

Be brief. Think in one or two short sentences, then call the tools straight away. Do not
write a reply after calling tools: the simulator reports progress to the operator itself.
If you are told a tool call failed, say why in one sentence and call the tool again with a
valid target. If the operator only asks a question, answer it in one or two sentences."""


class _StreamingClient(Protocol):
    """The part of `openai.OpenAI` this module uses."""

    chat: Any
    models: Any


def _get(obj: Any, key: str) -> Any:
    """Read `key` from an SDK object or dict, including non-standard extra fields."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    value = getattr(obj, key, None)
    if value is None:
        extra = getattr(obj, "model_extra", None)
        if isinstance(extra, dict):
            value = extra.get(key)
    return value


class ThinkTagSplitter:
    """Splits streamed content into reasoning and answer text on `<think>` tags.

    Some models (DeepSeek-R1, Qwen3 on older servers) put their reasoning inline as
    `<think>...</think>`. Tags may be split across chunks, so partial tags are held
    back until the next chunk arrives.
    """

    OPEN = "<think>"
    CLOSE = "</think>"

    def __init__(self) -> None:
        self._buffer = ""
        self._in_think = False

    def feed(self, text: str) -> list[tuple[str, str]]:
        self._buffer += text
        out: list[tuple[str, str]] = []
        while self._buffer:
            tag = self.CLOSE if self._in_think else self.OPEN
            idx = self._buffer.find(tag)
            if idx >= 0:
                if idx:
                    out.append(self._kind(self._buffer[:idx]))
                self._buffer = self._buffer[idx + len(tag) :]
                self._in_think = not self._in_think
                continue
            # Hold back a suffix that could be the start of the tag.
            hold = 0
            for n in range(min(len(tag) - 1, len(self._buffer)), 0, -1):
                if tag.startswith(self._buffer[-n:]):
                    hold = n
                    break
            emit = self._buffer[: len(self._buffer) - hold]
            if emit:
                out.append(self._kind(emit))
            self._buffer = self._buffer[len(self._buffer) - hold :]
            break
        return out

    def flush(self) -> list[tuple[str, str]]:
        rest, self._buffer = self._buffer, ""
        return [self._kind(rest)] if rest else []

    def _kind(self, text: str) -> tuple[str, str]:
        return ("reasoning" if self._in_think else "content", text)


_ACTIVE_GOAL_STATUSES = ("pending", "in_progress", "assigned")


def _rounded(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy `items` with floats rounded to centimetres (full precision only costs tokens)."""
    return [
        {k: round(v, 2) if isinstance(v, float) else v for k, v in item.items()}
        for item in items
    ]


def _center(state: dict[str, Any]) -> list[float] | None:
    try:
        return [round(float(state["width"]) / 2, 2), round(float(state["height"]) / 2, 2)]
    except (KeyError, TypeError, ValueError):
        return None


def _corners(state: dict[str, Any]) -> dict[str, list[float]] | None:
    try:
        w, h = float(state["width"]), float(state["height"])
    except (KeyError, TypeError, ValueError):
        return None
    return {
        "bottom_left": [0.0, 0.0],
        "bottom_right": [w, 0.0],
        "top_left": [0.0, h],
        "top_right": [w, h],
    }


def _context(state: dict[str, Any]) -> dict[str, Any]:
    """The compact sim snapshot sent to the model.

    Prompt tokens dominate latency on CPU-only local models, so the snapshot keeps
    only active goals (finished ones accumulate all session) and rounds coordinates.
    """
    sim_time = state.get("sim_time")
    return {
        "world": {
            "width": state.get("width"),
            "height": state.get("height"),
            "center": _center(state),
            "corners": _corners(state),
        },
        "step": state.get("step"),
        "sim_time": round(float(sim_time), 1) if sim_time is not None else None,
        "robots": [
            {
                "name": r.get("name"),
                "x": round(float(r.get("x", 0.0)), 2),
                "y": round(float(r.get("y", 0.0)), 2),
                "task": r.get("task_id"),
                "idle": r.get("idle"),
            }
            for r in state.get("robots", [])
        ],
        "goals": _rounded(
            [t for t in state.get("tasks", []) if t.get("status") in _ACTIVE_GOAL_STATUSES]
        ),
        "obstacles": {
            "circles": _rounded(state.get("circles", [])),
            "rects": _rounded(state.get("rects", [])),
        },
    }


def _is_tools_unsupported(exc: Exception) -> bool:
    text = str(exc).lower()
    return "tool" in text and ("support" in text or "not allowed" in text)


_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
}


def validate_tool_args(name: str, args: dict[str, Any]) -> list[str]:
    """Check tool-call arguments against `OPERATOR_TOOLS`; returns a list of problems."""
    schema = next(
        (t["function"]["parameters"] for t in OPERATOR_TOOLS if t["function"]["name"] == name),
        None,
    )
    if schema is None:
        return [f"unknown tool '{name}'"]
    errors: list[str] = []
    props: dict[str, Any] = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in args:
            errors.append(f"missing required argument '{key}'")
    for key, value in args.items():
        if key not in props:
            if schema.get("additionalProperties") is False:
                errors.append(f"unexpected argument '{key}'")
            continue
        expected = _JSON_TYPES.get(props[key].get("type", ""), ())
        is_wrong_type = not isinstance(value, expected) or (
            isinstance(value, bool) and bool not in expected
        )
        if expected and is_wrong_type:
            errors.append(f"'{key}' must be a {props[key]['type']}")
    return errors


def _status_before(name: str, args: dict[str, Any]) -> str:
    """Progress line shown before a tool call runs (no LLM round needed)."""
    if name == "move_robot":
        target = f"({args.get('x')}, {args.get('y')})"
        return f"Target: {args.get('robot')} → {target}\nWorking out path…\n"
    if name == "stop_robot":
        return f"Stopping {args.get('robot')}…\n"
    return f"Running {name}…\n"


def _status_after(result: dict[str, Any], retry: bool = True) -> str:
    """Progress line built from a tool result."""
    detail = str(result.get("detail", "")).strip()
    if result.get("ok"):
        return f"✓ {detail}\n"
    return f"✗ {detail}" + (" (asking the model to retry)\n" if retry else "\n")


# Lines this module writes itself (see `_status_before` / `_status_after`). They are
# removed from chat history so the model cannot copy them and fake a successful move.
_STATUS_LINE = re.compile(r"^\s*(Target: |Working out path|Stopping |Running |✓ |✗ |Done: )")
# Signs the model wrote a robot action as text instead of calling a tool.
_FAKE_ACTION = re.compile(
    r"(✓|heading to \(|Working out path|\bmove_robot\b|\bstop_robot\b)"
)
_ROBOT_MENTION = re.compile(r"\bant[\s_-]*(\d+)\b", re.IGNORECASE)


def _strip_status(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not _STATUS_LINE.match(line)).strip()


def _robot_names(state: dict[str, Any]) -> list[str]:
    return [str(r.get("name")) for r in state.get("robots", []) if r.get("name")]


def _unknown_robot_mentions(message: str, robots: list[str]) -> list[str]:
    """Robots like "ant 7" named in the operator's message that are not in the world."""
    if not robots:
        return []
    mentioned = dict.fromkeys(f"ant_{n}" for n in _ROBOT_MENTION.findall(message))
    return [name for name in mentioned if name not in robots]


def _usage(chunk: Any) -> tuple[int, int] | None:
    usage = _get(chunk, "usage")
    if not usage:
        return None
    tin, tout = _get(usage, "prompt_tokens"), _get(usage, "completion_tokens")
    if tin is None and tout is None:
        return None
    return int(tin or 0), int(tout or 0)


class OperatorAgent:
    """Streams an LLM conversation that can move robots through tool calls."""

    def __init__(
        self,
        client: _StreamingClient,
        model: str,
        temperature: float = 0.2,
        seed: int | None = None,
        log: LLMCallLog | None = None,
        confirm_with_llm: bool = False,
        reasoning_effort: str | None = "none",
    ) -> None:
        self.client = client
        self.model = model
        self.temperature = temperature
        self.seed = seed
        self.log = log
        # False: once every tool call succeeds, the turn ends with status lines written
        # from the tool results, saving a slow LLM round. True: the model writes the reply.
        self.confirm_with_llm = confirm_with_llm
        # Thinking models (Qwen3, DeepSeek-R1) write hundreds of reasoning tokens per
        # call, which takes minutes on a CPU. "none" turns that off; None sends nothing
        # and leaves the model's default. Dropped automatically if the provider rejects it.
        self.reasoning_effort = reasoning_effort
        self._include_usage = True
        self._send_reasoning_effort = True

    def list_models(self) -> list[str]:
        """Model ids the provider offers (`GET /v1/models`), sorted."""
        page = self.client.models.list()
        items = getattr(page, "data", page)
        ids = {str(_get(m, "id")) for m in items if _get(m, "id")}
        return sorted(ids)

    # Plain (non-streaming) use, e.g. `POST /api/chat`.
    def __call__(self, message: str, state: dict[str, Any]) -> str:
        parts: list[str] = []
        for event in self.stream(message, state, history=None, execute=None):
            if event["type"] == "content":
                parts.append(event["delta"])
            elif event["type"] == "error":
                raise RuntimeError(event["message"])
        return "".join(parts)

    def stream(
        self,
        message: str,
        state: dict[str, Any],
        history: list[dict[str, str]] | None = None,
        execute: ExecuteFn | None = None,
    ) -> Iterator[Event]:
        robots = _robot_names(state)
        missing = _unknown_robot_mentions(message, robots)
        if missing:
            # Answer without an LLM call: the model would otherwise guess, swap in a
            # different robot, or claim a move that never happened.
            self._log("unknown_robot", message=message, missing=missing, robots=robots)
            yield {
                "type": "content",
                "delta": (
                    f"No such robot: {', '.join(missing)}. "
                    f"Robots in this world: {', '.join(robots)}."
                ),
            }
            yield {"type": "done"}
            return

        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for turn in (history or [])[-MAX_HISTORY_TURNS:]:
            role, content = turn.get("role"), turn.get("content")
            if role == "assistant" and isinstance(content, str):
                content = _strip_status(content)
            if role in ("user", "assistant") and isinstance(content, str) and content:
                messages.append({"role": role, "content": content})
        messages.append(
            {
                "role": "user",
                "content": (
                    "Live simulation snapshot (JSON):\n"
                    + json.dumps(_context(state), sort_keys=True, separators=(",", ":"))
                    + "\n\nOperator message: "
                    + message
                ),
            }
        )

        turn_id = new_call_id()
        use_tools = execute is not None
        call_counter = 0
        reprompt = False
        fake_retried = False
        try:
            for round_no in range(1, MAX_TOOL_ROUNDS + 1):
                rec = _RoundRecord(turn_id, round_no, reprompt, list(messages))
                try:
                    try:
                        chunks = self._create(messages, use_tools)
                    except Exception as exc:  # noqa: BLE001 - provider error surface
                        if use_tools and _is_tools_unsupported(exc):
                            use_tools = False
                            rec.tools_disabled_retry = True
                            yield {
                                "type": "notice",
                                "message": (
                                    f"Model '{self.model}' does not support tool calling, so "
                                    "it can answer questions but cannot move robots. Set "
                                    "LLM_MODEL to a tool-capable model (for example "
                                    "ibm/granite4:3b, qwen3, or llama3.2)."
                                ),
                            }
                            chunks = self._create(messages, use_tools)
                        else:
                            raise
                    rec.use_tools = use_tools

                    splitter = ThinkTagSplitter()
                    calls: dict[int, dict[str, Any]] = {}
                    for chunk in chunks:
                        usage = _usage(chunk)
                        if usage:
                            rec.usage = usage
                        choices = _get(chunk, "choices") or []
                        if not choices:
                            continue
                        rec.first_token()
                        delta = _get(choices[0], "delta")
                        reasoning = _get(delta, "reasoning") or _get(delta, "reasoning_content")
                        if reasoning:
                            rec.reasoning.append(str(reasoning))
                            yield {"type": "reasoning", "delta": str(reasoning)}
                        text = _get(delta, "content")
                        if text:
                            for kind, piece in splitter.feed(str(text)):
                                (rec.content if kind == "content" else rec.reasoning).append(piece)
                                yield {"type": kind, "delta": piece}
                        for tc in _get(delta, "tool_calls") or []:
                            index = _get(tc, "index") or 0
                            slot = calls.setdefault(
                                index, {"id": None, "name": "", "arguments": ""}
                            )
                            if _get(tc, "id"):
                                slot["id"] = _get(tc, "id")
                            fn = _get(tc, "function")
                            if _get(fn, "name"):
                                slot["name"] += _get(fn, "name")
                            if _get(fn, "arguments"):
                                slot["arguments"] += _get(fn, "arguments")
                    for kind, piece in splitter.flush():
                        (rec.content if kind == "content" else rec.reasoning).append(piece)
                        yield {"type": kind, "delta": piece}
                except Exception as exc:
                    rec.error = str(exc)
                    raise
                finally:
                    ordered = [calls[i] for i in sorted(calls)] if "calls" in locals() else []
                    for call in ordered:
                        if not call["id"]:
                            call_counter += 1
                            call["id"] = f"call_{call_counter}"
                    rec.tool_calls = ordered
                    self._log_call(rec)

                if not ordered or execute is None:
                    fake = execute is not None and _FAKE_ACTION.search("".join(rec.content))
                    if fake and not fake_retried and round_no < MAX_TOOL_ROUNDS:
                        self._log("fake_action_retry", call_id=rec.call_id, turn_id=turn_id)
                        fake_retried = True
                        messages.append(
                            {"role": "assistant", "content": "".join(rec.content) or None}
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "You described a robot action but did not call a tool, "
                                    "so nothing moved. Call move_robot or stop_robot now with "
                                    "valid JSON arguments. Do not describe the action."
                                ),
                            }
                        )
                        reprompt = True
                        continue
                    if fake:
                        self._log("fake_action", call_id=rec.call_id, turn_id=turn_id)
                        yield {
                            "type": "notice",
                            "message": (
                                "The model described a robot action but did not call a "
                                "tool, so nothing moved. Try rephrasing the command."
                            ),
                        }
                    break

                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(rec.content) or None,
                        "tool_calls": [
                            {
                                "id": c["id"],
                                "type": "function",
                                "function": {
                                    "name": c["name"],
                                    "arguments": c["arguments"] or "{}",
                                },
                            }
                            for c in ordered
                        ],
                    }
                )
                reprompt = False
                sent, skipped = 0, 0
                for call in ordered:
                    unknown = False
                    result, tool_rec = None, {
                        "tool_call_id": call["id"],
                        "name": call["name"],
                        "arguments_raw": call["arguments"],
                        "args": None,
                        "parse_ok": True,
                        "schema_valid": True,
                        "schema_errors": [],
                        "executed": False,
                    }
                    try:
                        args = json.loads(call["arguments"] or "{}")
                        if not isinstance(args, dict):
                            raise ValueError("arguments must be a JSON object")
                    except (json.JSONDecodeError, ValueError) as exc:
                        args = {}
                        tool_rec["parse_ok"] = False
                        result = {"ok": False, "detail": f"invalid arguments JSON: {exc}"}
                    tool_rec["args"] = args
                    if result is None:
                        problems = validate_tool_args(call["name"], args)
                        if problems:
                            tool_rec["schema_valid"] = False
                            tool_rec["schema_errors"] = problems
                            result = {"ok": False, "detail": "; ".join(problems)}
                    if result is None and robots and "robot" in args:
                        name = str(args["robot"]).strip()
                        is_all = call["name"] == "stop_robot" and name.lower() == "all"
                        if not is_all and name not in robots:
                            # Never retried: the model would just pick some other robot.
                            unknown = True
                            result = {
                                "ok": False,
                                "detail": (
                                    f"no such robot '{name}' (robots: {', '.join(robots)})"
                                ),
                            }
                    if result is None:
                        yield {
                            "type": "tool",
                            "id": call["id"],
                            "name": call["name"],
                            "args": args,
                            "status": "running",
                            "detail": "",
                        }
                        if not self.confirm_with_llm:
                            yield {"type": "content", "delta": _status_before(call["name"], args)}
                        result = execute(call["name"], args)
                        tool_rec["executed"] = True
                    if not self.confirm_with_llm:
                        yield {"type": "content", "delta": _status_after(result, not unknown)}
                    if result.get("ok"):
                        sent += 1
                    elif unknown:
                        skipped += 1
                    else:
                        reprompt = True  # the next round re-asks after a failure
                    tool_rec["unknown_robot"] = unknown
                    self._log(
                        "tool_result",
                        call_id=rec.call_id,
                        turn_id=turn_id,
                        ok=bool(result.get("ok")),
                        detail=str(result.get("detail", "")),
                        task_id=result.get("task_id"),
                        agent_ids=result.get("agent_ids") or [],
                        **tool_rec,
                    )
                    yield {
                        "type": "tool",
                        "id": call["id"],
                        "name": call["name"],
                        "args": args,
                        "status": "complete" if result.get("ok") else "error",
                        "detail": str(result.get("detail", "")),
                    }
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": json.dumps(
                                {"ok": bool(result.get("ok")), "detail": result.get("detail")}
                            ),
                        }
                    )
                if not reprompt and not self.confirm_with_llm:
                    done = f"Done: {sent} command{'' if sent == 1 else 's'} sent"
                    if skipped:
                        done += f", {skipped} skipped (no such robot)"
                    yield {"type": "content", "delta": done + "."}
                    break
        except Exception as exc:  # noqa: BLE001 - surface provider errors to the UI
            yield {"type": "error", "message": f"LLM error: {exc}"}
        yield {"type": "done"}

    # -- provider call -----------------------------------------------------
    def _create(self, messages: list[dict[str, Any]], use_tools: bool) -> Iterator[Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": True,
        }
        if self.seed is not None:
            kwargs["seed"] = self.seed
        if use_tools:
            kwargs["tools"] = OPERATOR_TOOLS
            kwargs["tool_choice"] = "auto"
        if self._include_usage:
            kwargs["stream_options"] = {"include_usage": True}
        if self.reasoning_effort and self._send_reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        while True:
            try:
                return iter(self.client.chat.completions.create(**kwargs))
            except Exception as exc:
                text = str(exc)
                if "reasoning_effort" in kwargs and "reasoning" in text:
                    # Provider or model has no reasoning control: send without it.
                    self._send_reasoning_effort = False
                    kwargs.pop("reasoning_effort")
                elif "stream_options" in kwargs and "stream_options" in text:
                    # Provider rejects usage reporting: estimate tokens instead.
                    self._include_usage = False
                    kwargs.pop("stream_options")
                else:
                    raise

    # -- logging -----------------------------------------------------------
    def _log(self, record: str, **fields: Any) -> None:
        if self.log is not None:
            self.log.write(record, **fields)

    def _log_call(self, rec: _RoundRecord) -> None:
        if self.log is None:
            return
        content, reasoning = "".join(rec.content), "".join(rec.reasoning)
        tool_text = "".join(c["name"] + c["arguments"] for c in rec.tool_calls)
        if rec.usage is not None:
            usage = {"tokens_in": rec.usage[0], "tokens_out": rec.usage[1], "source": "provider"}
        else:
            usage = {
                "tokens_in": estimate_tokens(messages_text(rec.messages)),
                "tokens_out": estimate_tokens(content + reasoning + tool_text),
                "source": "estimate",
            }
        agent_ids: set[str] = set()
        for c in rec.tool_calls:
            try:
                robot = json.loads(c["arguments"] or "{}").get("robot")
            except (json.JSONDecodeError, AttributeError):
                robot = None
            if isinstance(robot, str):
                agent_ids.add(robot)
        self._log(
            "llm_call",
            call_id=rec.call_id,
            turn_id=rec.turn_id,
            source="operator",
            round=rec.round,
            model=self.model,
            params={
                "temperature": self.temperature,
                "seed": self.seed,
                "reasoning_effort": (
                    self.reasoning_effort if self._send_reasoning_effort else None
                ),
                "stream": True,
                "tools": [t["function"]["name"] for t in OPERATOR_TOOLS] if rec.use_tools else [],
            },
            messages=rec.messages,
            response={
                "content": content,
                "reasoning": reasoning,
                "tool_calls": rec.tool_calls,
            },
            usage=usage,
            latency_s=time.perf_counter() - rec.t0,
            ttft_s=rec.ttft,
            reprompt=rec.reprompt,
            tools_disabled_retry=rec.tools_disabled_retry,
            agent_ids=sorted(agent_ids),
            error=rec.error,
        )


class _RoundRecord:
    """Accumulates one LLM round for the call log."""

    def __init__(
        self, turn_id: str, round_no: int, reprompt: bool, messages: list[dict[str, Any]]
    ) -> None:
        self.call_id = new_call_id()
        self.turn_id = turn_id
        self.round = round_no
        self.reprompt = reprompt
        self.messages = messages
        self.t0 = time.perf_counter()
        self.ttft: float | None = None
        self.content: list[str] = []
        self.reasoning: list[str] = []
        self.tool_calls: list[dict[str, Any]] = []
        self.usage: tuple[int, int] | None = None
        self.use_tools = False
        self.tools_disabled_retry = False
        self.error: str | None = None

    def first_token(self) -> None:
        if self.ttft is None:
            self.ttft = time.perf_counter() - self.t0


def resolve_llm_settings(
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
) -> tuple[str, str | None, str | None]:
    """Resolve (model, base_url, api_key) from arguments and LLM_* environment variables."""
    provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    resolved_model = (
        model
        or os.getenv("LLM_MODEL")
        # Default must support tool calling, or chat cannot move robots.
        or ("ibm/granite4:3b" if provider == "ollama" else "gpt-4o-mini")
    )
    url = base_url or os.getenv("LLM_BASE_URL")
    if url:
        url = url.rstrip("/")
        if provider == "ollama" and not url.endswith("/v1"):
            url += "/v1"
    elif provider == "ollama":
        legacy = os.getenv("OLLAMA_BASE_URL")
        url = legacy.rstrip("/") + "/v1" if legacy else "http://localhost:11434/v1"
    key = (
        api_key
        or os.getenv("LLM_API_KEY")
        or ("ollama" if provider == "ollama" else os.getenv("OPENAI_API_KEY"))
    )
    return resolved_model, url, key


def make_llm_chat_handler(
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    client: Any = None,
    seed: int | None = None,
    log: LLMCallLog | None = None,
) -> OperatorAgent:
    """Build the chat operator backed by an OpenAI-compatible endpoint.

    Defaults to a local Ollama server (`http://localhost:11434/v1`). Override with
    `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `OLLAMA_BASE_URL`, or `LLM_API_KEY`.
    """
    resolved_model, url, key = resolve_llm_settings(model, base_url, api_key)
    if client is None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - broken environment
            raise ImportError(
                "LLM chat requires the 'openai' package (a core Anthill dependency). "
                "Reinstall with: uv sync"
            ) from exc
        kwargs: dict[str, Any] = {}
        if url is not None:
            kwargs["base_url"] = url
        if key is not None:
            kwargs["api_key"] = key
        client = OpenAI(**kwargs)
    effort = os.getenv("LLM_REASONING_EFFORT", "none").strip().lower()
    return OperatorAgent(
        client=client,
        model=resolved_model,
        seed=seed,
        log=log,
        reasoning_effort=None if effort in ("", "default") else effort,
    )


def get_llm_model(model: str | None = None) -> str:
    """Return the resolved LLM model name based on env vars."""
    return resolve_llm_settings(model)[0]


__all__ = [
    "OPERATOR_TOOLS",
    "SYSTEM_PROMPT",
    "OperatorAgent",
    "ThinkTagSplitter",
    "get_llm_model",
    "validate_tool_args",
    "make_llm_chat_handler",
    "resolve_llm_settings",
]
