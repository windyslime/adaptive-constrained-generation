from __future__ import annotations

from collections.abc import Mapping

from .domain import TaskSpec, WorkflowCondition
from .prompts import (
    BASE_SYSTEM_PROMPT,
    Message,
    natural_language_rules,
    repeated_rules,
    round_request,
    structured_rules,
)
from .rounds import get_round_plan, round_for

__all__ = ["Message", "compile_messages"]


def _as_message(value: Message | Mapping[str, str]) -> Message:
    if isinstance(value, Message):
        return value
    try:
        role = value["role"]
        content = value["content"]
    except (KeyError, TypeError) as exc:
        raise TypeError("history messages must contain role and content") from exc
    if role not in {"system", "user", "assistant"}:
        raise ValueError(f"unsupported message role: {role!r}")
    return Message(role=role, content=content)


def _fixed_script(task: TaskSpec, round_number: int) -> list[Message]:
    """Build the deterministic context script used by C2."""

    script = [
        Message(
            "user",
            "固定对话脚本：请记住以下长期规则，后续每轮都要继续遵守。\n"
            + "\n".join(f"- {rule}" for rule in task.long_term_rules),
        ),
        Message("assistant", "固定脚本记录：长期规则已载入，等待任务。"),
        Message(
            "user",
            "固定脚本示例：只调整表达方式，不替换材料事实；"
            "修改意见：优先保留关键术语和可核验内容。",
        ),
        Message("assistant", "固定脚本记录：示例和修改意见已载入。"),
    ]
    plan = get_round_plan(task)
    for previous in plan[: round_number - 1]:
        script.extend(
            (
                Message(
                    "user",
                    "固定脚本阶段 "
                    f"第 {previous.number} 轮（{previous.kind}）："
                    f"{previous.instruction}",
                ),
                Message(
                    "assistant",
                    f"固定脚本记录：第 {previous.number} 轮修改已保留，"
                    "未引入材料外事实，并准备下一轮规则变化。",
                ),
            )
        )
    return script


def compile_messages(
    task: TaskSpec,
    condition: WorkflowCondition,
    round_number: int,
    history: list[Message],
) -> list[Message]:
    """Compile the exact, deterministic messages for one workflow round."""

    round_spec = round_for(task, round_number)
    current = round_request(task, round_spec)
    system = Message("system", BASE_SYSTEM_PROMPT)
    prior = [_as_message(message) for message in history]

    if condition == "C1":
        return [system, *prior, Message("user", repeated_rules(task) + "\n\n" + current)]

    if condition == "C2":
        return [system, *_fixed_script(task, round_number), *prior, Message("user", current)]

    if condition == "C3":
        return [
            system,
            *prior,
            Message("user", natural_language_rules(task) + "\n\n" + current),
        ]

    if condition == "C4":
        structured_current = round_request(task, round_spec, include_facts=False)
        return [
            system,
            *prior,
            Message("user", structured_rules(task) + "\n\n" + structured_current),
        ]

    raise ValueError(f"unsupported workflow condition: {condition!r}")
