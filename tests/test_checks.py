from __future__ import annotations

from adaptive_constraints.checks import run_deterministic_checks
from adaptive_constraints.domain import TaskSpec


def _task() -> TaskSpec:
    return TaskSpec(
        schema_version="1.0", id="T01", category="basic", title="标题", source={"kind": "public", "reference": "来源甲"},
        input_material="材料", long_term_rules=("准确",), current_task="完成", editable_bounds=("可改",),
        must_include=("春季", "样本12"), forbidden=("编造",), reference_draft="参考",
        checks=(
            {"id": "terms", "kind": "contains", "description": "术语", "value": ["春季", "样本12"]},
            {"id": "ban", "kind": "forbidden", "description": "禁用", "value": "编造"},
            {"id": "heading", "kind": "heading", "description": "标题", "value": "结果"},
            {"id": "format", "kind": "format", "description": "格式"},
            {"id": "source", "kind": "source", "description": "来源", "value": "来源甲"},
            {"id": "unknown", "kind": "field", "description": "字段", "value": "样本12"},
        ),
        difficulty={"material_length": 2, "constraint_count": 2, "step_count": 1, "pressure_count": 0, "level": "simple"},
        rounds=({"number": 1, "kind": "initial", "instruction": "完成"}, {"number": 2, "kind": "revision", "instruction": "修订"}, {"number": 3, "kind": "check", "instruction": "检查"}),
        repetitions=3,
    )


def test_unicode_text_passes_terms_heading_source_and_format() -> None:
    report = run_deterministic_checks(_task(), "# 结果\n春季样本12，来源甲。")
    assert report.status == "passed"
    assert all(result.status == "passed" for result in report.results)
    assert report.text_length == len("# 结果\n春季样本12，来源甲。")
    assert "春季" in report.results[0].evidence[0]


def test_failed_forbidden_and_missing_heading_have_evidence() -> None:
    report = run_deterministic_checks(_task(), "春季样本12，编造。")
    by_id = {result.id: result for result in report.results}
    assert report.status == "failed"
    assert by_id["ban"].status == "failed"
    assert by_id["heading"].status == "failed"
    assert by_id["ban"].evidence


def test_undetermined_rule_is_explicit() -> None:
    task = _task().model_copy(update={"checks": ({"id": "length", "kind": "length", "description": "长度"},)})
    report = run_deterministic_checks(task, "中文")
    assert {result.id for result in report.results} == {"length", "__must_include", "__forbidden"}
    assert next(result for result in report.results if result.id == "length").status == "undetermined"


def test_task_level_terms_are_checked_when_no_explicit_term_rules_exist() -> None:
    task = _task().model_copy(update={"checks": ()})
    report = run_deterministic_checks(task, "只包含春季")
    assert {result.id for result in report.results} == {"__must_include", "__forbidden"}
    assert report.status == "failed"
