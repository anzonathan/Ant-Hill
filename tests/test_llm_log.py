"""LLM call log: per-call records, schema validation, re-prompts, and the `logs` CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from anthill.chat import OperatorAgent, validate_tool_args
from anthill.cli import main
from anthill.llm_log import LLMCallLog, read_log, summarize


class _Completions:
    """Round 1: invalid move (x is a string). Round 2: valid move. Round 3: text + usage."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(kwargs)
        n = len(self.calls)
        if n < 3:
            args = {"robot": "ant_0", "x": "left" if n == 1 else 2.0, "y": 3.0}
            return [
                {"choices": [{"delta": {"reasoning": f"round {n} thinking"}}]},
                *(
                    [{"choices": [], "usage": {"prompt_tokens": 321, "completion_tokens": 7}}]
                    if n == 2
                    else []
                ),
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": f"c{n}",
                                        "function": {
                                            "name": "move_robot",
                                            "arguments": json.dumps(args),
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
            ]
        return [
            {"choices": [{"delta": {"content": "Done."}}]},
            {"choices": [], "usage": {"prompt_tokens": 321, "completion_tokens": 7}},
        ]


class _Client:
    def __init__(self) -> None:
        self.chat = type("Chat", (), {"completions": _Completions()})()


def test_validate_tool_args() -> None:
    assert validate_tool_args("move_robot", {"robot": "a", "x": 1, "y": 2.5}) == []
    assert "missing required argument 'y'" in validate_tool_args(
        "move_robot", {"robot": "a", "x": 1}
    )
    assert "'x' must be a number" in validate_tool_args(
        "move_robot", {"robot": "a", "x": "1", "y": 2}
    )
    assert "'x' must be a number" in validate_tool_args(
        "move_robot", {"robot": "a", "x": True, "y": 2}
    )
    assert "unexpected argument 'z'" in validate_tool_args("stop_robot", {"robot": "a", "z": 1})
    assert validate_tool_args("fly", {}) == ["unknown tool 'fly'"]


def test_operator_logs_calls_schema_failures_and_reprompts(tmp_path: Path) -> None:
    log = LLMCallLog(tmp_path / "run.jsonl", run_id="run42")
    client = _Client()
    agent = OperatorAgent(client=client, model="fake", temperature=0.1, seed=7, log=log)
    executed: list[dict] = []

    def execute(name: str, args: dict) -> dict:
        executed.append(args)
        return {"ok": True, "detail": "moving", "task_id": "cmd_1", "agent_ids": ["ant_0"]}

    events = list(agent.stream("move ant_0", {"robots": []}, execute=execute))
    assert events[-1]["type"] == "done"
    assert executed == [{"robot": "ant_0", "x": 2.0, "y": 3.0}]  # invalid call never ran
    # The seed and usage request reach the provider.
    assert client.chat.completions.calls[0]["seed"] == 7
    assert client.chat.completions.calls[0]["stream_options"] == {"include_usage": True}

    records = read_log(log.path)
    assert {r["run_id"] for r in records} == {"run42"}
    calls = [r for r in records if r["record"] == "llm_call"]
    tools = [r for r in records if r["record"] == "tool_result"]
    assert [c["round"] for c in calls] == [1, 2]  # success ends the turn
    assert [c["reprompt"] for c in calls] == [False, True]
    assert len({c["turn_id"] for c in calls}) == 1
    first = calls[0]
    assert first["model"] == "fake"
    assert first["params"]["temperature"] == 0.1 and first["params"]["seed"] == 7
    assert first["messages"][0]["role"] == "system"
    assert first["response"]["reasoning"] == "round 1 thinking"
    assert first["agent_ids"] == ["ant_0"]
    assert first["usage"]["source"] == "estimate"
    assert calls[1]["usage"] == {"tokens_in": 321, "tokens_out": 7, "source": "provider"}

    assert tools[0]["schema_valid"] is False and tools[0]["executed"] is False
    assert tools[0]["schema_errors"] == ["'x' must be a number"]
    assert tools[1]["ok"] is True and tools[1]["task_id"] == "cmd_1"
    assert tools[1]["call_id"] == calls[1]["call_id"]

    stats = summarize(records)
    assert stats["llm_calls"] == 2 and stats["chat_turns"] == 1
    assert stats["reprompts"] == 1 and stats["tool_schema_failures"] == 1
    assert stats["tool_successes"] == 1 and stats["calls_with_reasoning"] == 2


def test_logs_cli_summary_and_sample(tmp_path: Path, capsys: Any) -> None:
    log = LLMCallLog(tmp_path / "run.jsonl", run_id="r1")
    agent = OperatorAgent(client=_Client(), model="fake", log=log)
    list(agent.stream("go", {}, execute=lambda n, a: {"ok": True, "detail": "ok"}))

    assert main(["logs", "summary", str(log.path)]) == 0
    out = capsys.readouterr().out
    assert "llm calls:       2 in 1 chat turns" in out
    assert "re-prompts:      1" in out

    assert main(["logs", "summary", "--json", str(log.path)]) == 0
    assert json.loads(capsys.readouterr().out)["tokens_in"] > 0

    sheet = tmp_path / "review.md"
    assert main(["logs", "sample", str(log.path), "-n", "50", "--out", str(sheet)]) == 0
    text = sheet.read_text()
    assert text.startswith("# LLM reasoning review")
    assert "round 1 thinking" in text and "Reasoning sound?" in text


def test_queen_client_logs_non_streaming_calls(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from anthill.queen.llm import OpenAICompatibleClient

    message = SimpleNamespace(
        content="",
        reasoning="ant_0 is nearest to t1",
        model_extra={},
        tool_calls=[
            SimpleNamespace(
                id="q1",
                function=SimpleNamespace(
                    name="assign_task", arguments='{"ant_name": "ant_0", "task_id": "t1"}'
                ),
            )
        ],
    )
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
    )
    seen: dict[str, Any] = {}

    def create(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return response

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    log = LLMCallLog(tmp_path / "q.jsonl", run_id="rq")
    client = OpenAICompatibleClient(model="m", client=fake, seed=3, log=log)
    calls = client.complete_with_tools([{"role": "user", "content": "plan"}], tools=[])
    assert calls == [{"name": "assign_task", "arguments": {"ant_name": "ant_0", "task_id": "t1"}}]
    assert seen["seed"] == 3
    (rec,) = read_log(log.path)
    assert rec["source"] == "queen" and rec["call_id"] == client.last_call_id
    assert rec["usage"] == {"tokens_in": 100, "tokens_out": 20, "source": "provider"}
    assert rec["response"]["reasoning"] == "ant_0 is nearest to t1"
