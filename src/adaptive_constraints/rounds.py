from __future__ import annotations

from copy import deepcopy

from .domain import RoundSpec, TaskSpec


def get_round_plan(task: TaskSpec) -> tuple[RoundSpec, ...]:
    """Return the task's immutable, pre-declared 3- or 9-round script."""

    expected = 3 if task.category == "basic" else 9
    plan = tuple(task.rounds)
    if len(plan) != expected:
        raise ValueError(f"{task.category} tasks require exactly {expected} rounds")
    expected_numbers = tuple(range(1, expected + 1))
    if tuple(round_spec.number for round_spec in plan) != expected_numbers:
        raise ValueError("round numbers must be consecutive and start at 1")
    return tuple(deepcopy(round_spec) for round_spec in plan)


def round_for(task: TaskSpec, round_number: int) -> RoundSpec:
    plan = get_round_plan(task)
    if not 1 <= round_number <= len(plan):
        raise ValueError(f"round_number must be between 1 and {len(plan)}")
    return plan[round_number - 1]
