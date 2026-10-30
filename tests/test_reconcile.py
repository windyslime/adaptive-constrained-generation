from __future__ import annotations

import hashlib
from pathlib import Path

from adaptive_constraints.checks import run_deterministic_checks
from adaptive_constraints.domain import TaskSpec
from adaptive_constraints.judge import ModelCheckReport, run_model_checks
from adaptive_constraints.reconcile import reconcile_checks


def _task() -> TaskSpec:
    return TaskSpec(
        schema_version="1.0", id="T02", category="basic", title="标题", source={"kind": "self_authored", "reference": "材料"},
        input_material="材料", long_term_rules=("准确",), current_task="完成", editable_bounds=("可改",),
        must_include=("术语",), forbidden=("禁词",), reference_draft="参考",
        checks=({"id": "term", "kind": "contains", "description": "术语", "value": "术语"},),
        difficulty={"material_length": 2, "constraint_count": 2, "step_count": 1, "pressure_count": 0, "level": "simple"},
        rounds=({"number": 1, "kind": "initial", "instruction": "完成"}, {"number": 2, "kind": "revision", "instruction": "修订"}, {"number": 3, "kind": "check", "instruction": "检查"}),
        repetitions=3,
    )


class FakeJudge:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model_ids: list[str] = []

    def generate(self, messages, model, seed):
        from adaptive_constraints.model_client import ModelResponse

        self.model_ids.append(model.id)
        return ModelResponse(self.text, {}, "judge-request", {}, 1, model.id, model.temperature, model.max_output_tokens, seed)


def test_model_checks_uses_configured_judge_and_parses_json(tmp_path) -> None:
    fake = FakeJudge('{"status":"passed","evidence":["术语出现"],"confidence":0.95}')
    config_path = Path("configs/experiment.json")
    report = run_model_checks(_task(), "术语", fake, config_path=config_path)
    assert report.status == "passed"
    assert report.confidence == 0.95
    assert fake.model_ids == ["judge"]
    assert report.config_id == "judge"
    assert report.model_name == "deepseek-flash"
    assert report.platform == "deepseek"
    assert report.temperature == 0.0
    assert report.max_output_tokens == 8192
    assert report.seed == 301
    assert report.request_messages
    assert report.timestamp
    assert report.elapsed_ms == 1
    assert report.request_id == "judge-request"
    assert report.config_sha256 == hashlib.sha256(config_path.read_bytes()).hexdigest()
    dumped = report.to_dict()
    assert dumped["config_sha256"] == report.config_sha256
    assert dumped["request_messages"] == list(report.request_messages)


def test_invalid_json_and_low_confidence_need_review() -> None:
    invalid = run_model_checks(_task(), "术语", FakeJudge("not json"))
    assert invalid.needs_human_review
    low = run_model_checks(_task(), "术语", FakeJudge('{"status":"passed","evidence":"ok","confidence":0.2}'))
    assert low.needs_human_review


def test_conflict_is_marked_for_human_review() -> None:
    deterministic = run_deterministic_checks(_task(), "术语")
    model = ModelCheckReport("T02", "failed", ("模型不同意",), 0.95, "judge", "{}")
    merged = reconcile_checks(deterministic, model)
    assert merged.needs_human_review
    assert merged.results[0].status == "needs_human_review"
