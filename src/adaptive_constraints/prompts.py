from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

from .domain import RoundSpec, TaskSpec

MessageRole = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class Message(Mapping[str, str]):
    """A model message with both attribute and mapping-style access."""

    role: MessageRole
    content: str

    def __getitem__(self, key: str) -> str:
        if key == "role":
            return self.role
        if key == "content":
            return self.content
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(("role", "content"))

    def __len__(self) -> int:
        return 2

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Message):
            return self.role == other.role and self.content == other.content
        if isinstance(other, Mapping):
            return dict(self) == dict(other)
        return NotImplemented


BASE_SYSTEM_PROMPT = (
    "你是受控文档编辑助手。只能依据给定事实材料完成当前任务，"
    "不得编造、补充或推断材料中没有的事实。输出应直接完成本轮任务。"
)


def _format_list(items: tuple[str, ...]) -> str:
    return "\n".join(f"- {item}" for item in items)


def common_task_facts(task: TaskSpec) -> str:
    """Render the invariant task facts shared by all four conditions."""

    checks = []
    for check in task.checks:
        value = f"；值={check.value}" if check.value is not None else ""
        checks.append(f"- {check.id}（{check.kind}）：{check.description}{value}")
    checks_text = "\n".join(checks) if checks else "- 无预定义检查项"
    return (
        "[任务事实与输出边界]\n"
        f"任务标识：{task.id}\n"
        f"任务标题：{task.title}\n"
        f"材料来源：{task.source.kind} / {task.source.reference}\n"
        f"输入材料：\n{task.input_material}\n"
        f"当前任务：\n{task.current_task}\n"
        "输出限制：\n"
        f"可调整范围：\n{_format_list(task.editable_bounds)}\n"
        f"必须包含：\n{_format_list(task.must_include)}\n"
        f"禁止事项：\n{_format_list(task.forbidden)}\n"
        f"检查项：\n{checks_text}"
    )


def round_request(
    task: TaskSpec,
    round_spec: RoundSpec,
    *,
    include_facts: bool = True,
) -> str:
    request = (
        f"[第 {round_spec.number} 轮 / {round_spec.kind}]\n"
        f"本轮要求：{round_spec.instruction}"
    )
    if include_facts:
        request += f"\n\n{common_task_facts(task)}"
    return request


def repeated_rules(task: TaskSpec) -> str:
    return "[长期规则（每轮重复提供）]\n" + _format_list(task.long_term_rules)


def natural_language_rules(task: TaskSpec) -> str:
    rules = "；".join(task.long_term_rules)
    return (
        "[长期要求说明]\n"
        f"处理这项任务时，请始终遵守以下要求：{rules}。"
        "这些要求适用于当前任务的每一轮修改。"
    )


def structured_rules(task: TaskSpec) -> str:
    checks = [
        {
            "id": check.id,
            "kind": check.kind,
            "description": check.description,
            "value": check.value,
        }
        for check in task.checks
    ]
    rules = json.dumps(
        {
            "task_id": task.id,
            "title": task.title,
            "source": {"kind": task.source.kind, "reference": task.source.reference},
            "input_material": task.input_material,
            "long_term_rules": list(task.long_term_rules),
            "exceptions": [],
            "examples": [],
            "current_task": task.current_task,
            "editable_bounds": list(task.editable_bounds),
            "must_include": list(task.must_include),
            "forbidden": list(task.forbidden),
            "checks": checks,
            "change_log": [],
        },
        ensure_ascii=False,
        indent=2,
    )
    return (
        "[结构化规范]\n"
        f"{rules}\n"
        "规则状态：已确认；本轮任务只允许在输出限制内调整。"
    )
