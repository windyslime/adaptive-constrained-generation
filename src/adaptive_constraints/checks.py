from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Mapping

from .domain import CheckRule, TaskSpec

CheckStatus = Literal["passed", "failed", "undetermined"]


@dataclass(frozen=True, slots=True)
class CheckResult:
    id: str
    kind: str
    description: str
    status: CheckStatus
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "description": self.description,
            "status": self.status,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True, slots=True)
class CheckReport:
    task_id: str
    text_length: int
    results: tuple[CheckResult, ...]

    @property
    def items(self) -> tuple[CheckResult, ...]:
        return self.results

    @property
    def checks(self) -> tuple[CheckResult, ...]:
        return self.results

    @property
    def status(self) -> CheckStatus:
        statuses = {result.status for result in self.results}
        if "failed" in statuses:
            return "failed"
        if "undetermined" in statuses or not statuses:
            return "undetermined"
        return "passed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "text_length": self.text_length,
            "status": self.status,
            "results": [result.to_dict() for result in self.results],
        }


def _terms(value: object, fallback: tuple[str, ...] = ()) -> tuple[str, ...]:
    if value is None:
        return fallback
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return ()


def _evidence(text: str, term: str, *, present: bool) -> str:
    if not present:
        return f"未找到：{term}"
    index = text.find(term)
    start = max(0, index - 20)
    end = min(len(text), index + len(term) + 20)
    return f"找到：{term}；位置={index}；片段={text[start:end]}"


def _term_check(rule: CheckRule, text: str, terms: tuple[str, ...], *, forbidden: bool) -> CheckResult:
    if not terms:
        return CheckResult(rule.id, rule.kind, rule.description, "undetermined", ("规则未提供可检查的术语",))
    found = tuple(term for term in terms if term in text)
    if forbidden:
        status: CheckStatus = "failed" if found else "passed"
        evidence = tuple(_evidence(text, term, present=True) for term in found) or ("未找到禁用词",)
    else:
        missing = tuple(term for term in terms if term not in text)
        status = "failed" if missing else "passed"
        evidence = tuple(_evidence(text, term, present=term in text) for term in terms)
    return CheckResult(rule.id, rule.kind, rule.description, status, evidence)


def _length_check(rule: CheckRule, text: str) -> CheckResult:
    value = rule.value
    length = len(text)
    if isinstance(value, Mapping):
        minimum = value.get("min", value.get("minimum"))
        maximum = value.get("max", value.get("maximum"))
        if isinstance(minimum, int) or isinstance(maximum, int):
            passed = (minimum is None or length >= minimum) and (maximum is None or length <= maximum)
            return CheckResult(
                rule.id,
                rule.kind,
                rule.description,
                "passed" if passed else "failed",
                (f"字符数={length}；最小={minimum}；最大={maximum}",),
            )
    if isinstance(value, int):
        passed = length == value
        evidence = (f"字符数={length}；要求={value}",)
        return CheckResult(rule.id, rule.kind, rule.description, "passed" if passed else "failed", evidence)
    if isinstance(value, str) and value.isdigit():
        expected = int(value)
        return _length_check(rule.model_copy(update={"value": expected}), text)
    return CheckResult(rule.id, rule.kind, rule.description, "undetermined", ("未提供明确字数边界",))


def _heading_check(rule: CheckRule, text: str) -> CheckResult:
    headings = tuple(re.findall(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.MULTILINE))
    expected = _terms(rule.value)
    if not expected:
        return CheckResult(rule.id, rule.kind, rule.description, "undetermined", ("未提供必需标题",))
    missing = tuple(item for item in expected if item not in headings)
    evidence = tuple(f"标题={heading}" for heading in headings) or ("未找到 Markdown 标题",)
    if missing:
        evidence += tuple(f"缺少标题={item}" for item in missing)
    return CheckResult(rule.id, rule.kind, rule.description, "failed" if missing else "passed", evidence)


def _format_check(rule: CheckRule, text: str) -> CheckResult:
    if not text.strip():
        return CheckResult(rule.id, rule.kind, rule.description, "failed", ("输出为空",))
    if "\x00" in text:
        return CheckResult(rule.id, rule.kind, rule.description, "failed", ("包含 NUL 字符",))
    if isinstance(rule.value, str) and rule.value:
        passed = rule.value in text
        return CheckResult(rule.id, rule.kind, rule.description, "passed" if passed else "failed", (_evidence(text, rule.value, present=passed),))
    return CheckResult(rule.id, rule.kind, rule.description, "passed", ("文本非空且不含 NUL 字符",))


def _source_check(rule: CheckRule, task: TaskSpec, text: str) -> CheckResult:
    sources = _terms(rule.value)
    if not sources and task.source.kind == "public":
        sources = (task.source.reference,)
    if not sources:
        return CheckResult(rule.id, rule.kind, rule.description, "undetermined", ("未提供可验证的引用来源标记",))
    return _term_check(rule, text, sources, forbidden=False)


def _field_check(rule: CheckRule, text: str) -> CheckResult:
    fields = _terms(rule.value)
    if not fields:
        return CheckResult(rule.id, rule.kind, rule.description, "undetermined", ("未提供字段值",))
    return _term_check(rule, text, fields, forbidden=False)


def _check_rule(rule: CheckRule, task: TaskSpec, text: str) -> CheckResult:
    if isinstance(rule, Mapping):
        rule = CheckRule.model_validate(rule)
    if rule.kind == "contains":
        return _term_check(rule, text, _terms(rule.value, task.must_include), forbidden=False)
    if rule.kind == "forbidden":
        return _term_check(rule, text, _terms(rule.value, task.forbidden), forbidden=True)
    if rule.kind == "length":
        return _length_check(rule, text)
    if rule.kind == "heading":
        return _heading_check(rule, text)
    if rule.kind == "format":
        return _format_check(rule, text)
    if rule.kind == "source":
        return _source_check(rule, task, text)
    if rule.kind == "field":
        return _field_check(rule, text)
    return CheckResult(rule.id, rule.kind, rule.description, "undetermined", (f"不支持的检查类型：{rule.kind}",))


def run_deterministic_checks(task: TaskSpec, text: str) -> CheckReport:
    """Run fixed, explainable checks without changing the candidate text."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    rules = list(task.checks)
    kinds = {rule.kind if isinstance(rule, CheckRule) else rule.get("kind") for rule in rules}
    if "contains" not in kinds and task.must_include:
        rules.append(
            CheckRule(
                id="__must_include",
                kind="contains",
                description="任务必备术语",
                value=list(task.must_include),
            )
        )
    if "forbidden" not in kinds and task.forbidden:
        rules.append(
            CheckRule(
                id="__forbidden",
                kind="forbidden",
                description="任务禁用词",
                value=list(task.forbidden),
            )
        )
    results = tuple(_check_rule(rule, task, text) for rule in rules)
    return CheckReport(task_id=task.id, text_length=len(text), results=results)
