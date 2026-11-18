"""Tool definitions and argument validators for LLMQueen (Milestone 7)."""

from __future__ import annotations

import json
from typing import Any

from anthill.core.colony import ColonySnapshot
from anthill.core.task import Assignment, Task, TaskStatus, TaskType

VALID_SKILLS: tuple[str, ...] = ("navigate", "pick", "place", "pick_place")


def get_queen_tool_schemas() -> list[dict[str, Any]]:
    """Return JSON Schema tool definitions for LLMQueen skill/task dispatch."""
    return [
        {
            "type": "function",
            "function": {
                "name": "assign_task",
                "description": (
                    "Assign one pending swarm task to an idle ant. Only use idle ants "
                    "and pending unclaimed task ids from the provided snapshot."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "ant_name": {
                            "type": "string",
                            "description": "Name of an idle ant from the colony snapshot.",
                        },
                        "task_id": {
                            "type": "string",
                            "description": "Id of a pending task from the provided task list.",
                        },
                        "skill_name": {
                            "type": "string",
                            "enum": list(VALID_SKILLS),
                            "default": "navigate",
                            "description": "Skill used to execute the task.",
                        },
                        "target": {
                            "description": (
                                "Goal as [x, y], or [[pick_x, pick_y], [place_x, place_y]] "
                                "for pick_place. Omit to use the task's own goal."
                            ),
                            "oneOf": [
                                {
                                    "type": "array",
                                    "items": {"type": "number"},
                                    "minItems": 2,
                                    "maxItems": 2,
                                },
                                {
                                    "type": "array",
                                    "items": {
                                        "type": "array",
                                        "items": {"type": "number"},
                                        "minItems": 2,
                                        "maxItems": 2,
                                    },
                                    "minItems": 2,
                                    "maxItems": 2,
                                },
                                {"type": "null"},
                            ],
                        },
                    },
                    "required": ["ant_name", "task_id"],
                    "additionalProperties": False,
                },
            },
        }
    ]


def _coerce_point(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        return (float(value[0]), float(value[1]))
    except (TypeError, ValueError):
        return None


def validate_assignment_arguments(
    arguments: Any,
    snapshot: ColonySnapshot,
    tasks: list[Task],
) -> tuple[Assignment | None, str | None]:
    """Validate one tool-call argument dict and convert it to an `Assignment`."""
    if not isinstance(arguments, dict):
        return None, "arguments must be a JSON object"

    ant_name = arguments.get("ant_name")
    task_id = arguments.get("task_id")
    if not isinstance(ant_name, str) or not ant_name:
        return None, "ant_name must be a non-empty string"
    if not isinstance(task_id, str) or not task_id:
        return None, "task_id must be a non-empty string"
    if ant_name not in snapshot.ant_states:
        return None, f"unknown ant '{ant_name}'"
    if ant_name not in snapshot.idle_ants:
        return None, f"ant '{ant_name}' is not idle"

    task = next((t for t in tasks if t.id == task_id), None)
    if task is None:
        return None, f"unknown task '{task_id}'"
    if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
        return None, f"task '{task_id}' is already {task.status.value}"
    claimant = snapshot.trails.get_claimant(task_id)
    if claimant is not None and claimant != ant_name:
        return None, f"task '{task_id}' is already claimed by '{claimant}'"

    skill_name = arguments.get("skill_name", "navigate")
    if skill_name not in VALID_SKILLS:
        return None, f"invalid skill_name '{skill_name}'"
    if task.kind == TaskType.PICK_PLACE and skill_name == "navigate":
        skill_name = "pick_place"

    target = arguments.get("target")
    if target is None:
        if skill_name == "pick_place":
            pick = task.pick_pose
            place = task.place_pose or task.goal
            if pick is None:
                pick = task.goal
            target = (pick, place)
        else:
            target = task.goal
    elif skill_name == "pick_place":
        if not isinstance(target, (list, tuple)) or len(target) != 2:
            return None, "pick_place target must be [[pick_x, pick_y], [place_x, place_y]]"
        pick_point = _coerce_point(target[0])
        place_point = _coerce_point(target[1])
        if pick_point is None or place_point is None:
            return None, "pick_place target contains invalid coordinates"
        target = (pick_point, place_point)
    else:
        point = _coerce_point(target)
        if point is None:
            return None, "target must be [x, y]"
        target = point

    return (
        Assignment(
            ant_name=ant_name,
            task_id=task_id,
            skill_name=skill_name,
            target=target,
        ),
        None,
    )


def tool_calls_to_assignments(
    tool_calls: Any,
    snapshot: ColonySnapshot,
    tasks: list[Task],
) -> tuple[list[Assignment], list[str]]:
    """Validate a list of tool calls, rejecting malformed or duplicate assignments."""
    if not isinstance(tool_calls, list):
        return [], ["tool calls must be a list"]

    assignments: list[Assignment] = []
    errors: list[str] = []
    used_ants: set[str] = set()
    used_tasks: set[str] = set()

    for call in tool_calls:
        if not isinstance(call, dict):
            errors.append("tool call must be an object")
            continue
        if isinstance(call.get("function"), dict):
            call = call["function"]
        name = call.get("name")
        if name not in ("assign_task", "assign", "dispatch_task", "delegate"):
            errors.append(f"unknown tool '{name}'")
            continue
        arguments = call.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                errors.append("tool arguments are not valid JSON")
                continue
        assignment, error = validate_assignment_arguments(arguments, snapshot, tasks)
        if error is not None or assignment is None:
            errors.append(error or "invalid assignment")
            continue
        if assignment.ant_name in used_ants:
            errors.append(f"duplicate assignment for ant '{assignment.ant_name}'")
            continue
        if assignment.task_id in used_tasks:
            errors.append(f"duplicate assignment for task '{assignment.task_id}'")
            continue
        used_ants.add(assignment.ant_name)
        used_tasks.add(assignment.task_id)
        assignments.append(assignment)

    return assignments, errors


__all__ = [
    "VALID_SKILLS",
    "get_queen_tool_schemas",
    "tool_calls_to_assignments",
    "validate_assignment_arguments",
]
