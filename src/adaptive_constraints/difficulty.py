"""Difficulty scoring for adaptive-constraint editing tasks.

The corpus stores the four observable difficulty dimensions in each task.  This
module derives those dimensions from the task payload so the stored metadata can
be checked rather than trusted blindly.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from .domain import DifficultyLevel, TaskSpec


@dataclass(frozen=True)
class DifficultyResult:
    """Computed difficulty dimensions, score, and level for one task."""

    material_length: int
    constraint_count: int
    step_count: int
    pressure_count: int
    score: int
    level: DifficultyLevel

    def as_dict(self) -> dict[str, Any]:
        """Return the result in the shape used by task JSON metadata."""

        return asdict(self)


_NUMBERED_STEP = re.compile(r"(?:^|\n)\s*(?:\d+[.)]|[-*])\s+")
_PRESSURE_MARKER = re.compile(r"^压力条件\s*[：:]")


def _mapping(task: TaskSpec | Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(task, TaskSpec):
        return task.model_dump(mode="json")
    if isinstance(task, Mapping):
        return task
    raise TypeError("task must be a TaskSpec or mapping")


def _count_steps(current_task: str) -> int:
    numbered = len(_NUMBERED_STEP.findall(current_task))
    if numbered:
        return numbered
    sentences = re.findall(r"[^。！？.!?]+[。！？.!?]", current_task)
    return max(1, len(sentences))


def _count_pressure_conditions(task: Mapping[str, Any]) -> int:
    explicit = task.get("pressure_conditions")
    if isinstance(explicit, (list, tuple)):
        return len(explicit)
    checks = task.get("checks", ())
    return sum(
        1
        for check in checks
        if isinstance(check, Mapping)
        and _PRESSURE_MARKER.match(str(check.get("description", "")))
    )


def _bucket(value: int, simple_max: int, general_max: int) -> int:
    if value <= simple_max:
        return 1
    if value <= general_max:
        return 2
    return 3


def score_task_difficulty(task: TaskSpec | Mapping[str, Any]) -> DifficultyResult:
    """Score a task from material, constraints, steps, and pressure conditions.

    Each dimension contributes one, two, or three points.  The thresholds are
    deliberately small and explicit so they remain stable as the corpus grows:
    material length uses characters (180/420), constraints use rule entries
    (6/10), steps use numbered instructions (2/5), and pressure conditions use
    marked check rules (0/2).  Total scores 4-5 are simple, 6-8 general, and
    9-12 difficult.
    """

    data = _mapping(task)
    material = str(data.get("input_material", ""))
    constraint_count = sum(
        len(data.get(field) or ())
        for field in ("long_term_rules", "editable_bounds", "must_include", "forbidden")
    )
    material_length = len(material)
    step_count = _count_steps(str(data.get("current_task", "")))
    pressure_count = _count_pressure_conditions(data)

    score = (
        _bucket(material_length, 180, 420)
        + _bucket(constraint_count, 6, 10)
        + _bucket(step_count, 2, 5)
        + _bucket(pressure_count, 0, 2)
    )
    level: DifficultyLevel
    if score <= 5:
        level = "simple"
    elif score <= 8:
        level = "general"
    else:
        level = "difficult"
    return DifficultyResult(
        material_length=material_length,
        constraint_count=constraint_count,
        step_count=step_count,
        pressure_count=pressure_count,
        score=score,
        level=level,
    )
