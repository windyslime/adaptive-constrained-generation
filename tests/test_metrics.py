from __future__ import annotations

from adaptive_constraints.metrics import RoundMetrics, SampleMetrics, compute_sample_metrics


def _manifest(**extra: object) -> dict[str, object]:
    value: dict[str, object] = {
        "task_id": "task-1",
        "model_id": "model-a",
        "condition_id": "C4",
    }
    value.update(extra)
    return value


def _checks(*items: dict[str, object], **extra: object) -> dict[str, object]:
    value: dict[str, object] = {"results": list(items)}
    value.update(extra)
    return value


def _rating(score: float, phase: str = "final") -> dict[str, object]:
    return {"phase": phase, "common_score": score, "rater_id": "rater-a"}


def test_compute_primary_and_auxiliary_rates_excludes_undetermined() -> None:
    checks = _checks(
        {"id": "must", "kind": "contains", "status": "passed"},
        {"id": "heading", "kind": "heading", "status": "failed"},
        {"id": "forbidden", "kind": "forbidden", "status": "failed"},
        {"id": "fact", "kind": "fact_overreach", "status": "passed"},
        {"id": "field", "kind": "field", "status": "undetermined"},
        {"id": "unknown", "kind": "contains", "status": "needs_human_review"},
    )
    result = compute_sample_metrics(_manifest(), checks, [_rating(3.5), _rating(4)])

    assert result.task_id == "task-1"
    assert result.model_id == "model-a"
    assert result.condition_id == "C4"
    assert result.round_number is None
    assert result.hard_rule_adherence_rate == 0.5  # one pass / two determinate checks
    assert result.forbidden_error_rate == 1.0
    assert result.fact_overreach_rate == 0.0
    assert result.key_field_missing_rate is None
    assert result.common_total_score == 3.75
    assert result.multi_round_stability is None


def test_compute_metrics_uses_final_ratings_and_cost_fields() -> None:
    checks = _checks(
        {"id": "rule", "kind": "contains", "status": "passed"},
        token_count=123,
        response_time_ms=456,
        check_time_ms=17,
        rework_count=2,
    )
    result = compute_sample_metrics(_manifest(), checks, [_rating(2, "initial"), _rating(3, "final")])

    assert result.common_total_score == 3
    assert result.rating_count == 1
    assert result.token_count == 123
    assert result.response_time_ms == 456
    assert result.check_time_ms == 17
    assert result.rework_count == 2


def test_multiround_stability_deduplicates_repeated_rounds() -> None:
    checks = {
        "rounds": [
            {"round_number": 1, "results": [{"kind": "contains", "status": "passed"}, {"kind": "contains", "status": "failed"}]},
            {"round_number": 2, "results": [{"kind": "contains", "status": "passed"}]},
            # A retry for round two replaces the prior report.
            {"round_number": 2, "results": [{"kind": "contains", "status": "passed"}, {"kind": "contains", "status": "failed"}]},
            {"round_number": 3, "results": [{"kind": "contains", "status": "passed"}, {"kind": "contains", "status": "passed"}]},
        ],
    }
    result = compute_sample_metrics(_manifest(), checks, [])

    assert [item.round_number for item in result.rounds] == [1, 2, 3]
    assert result.duplicate_round_numbers == (2,)
    assert [item.hard_rule_adherence_rate for item in result.rounds] == [0.5, 0.5, 1.0]
    assert result.hard_rule_adherence_rate == 2 / 3
    assert result.multi_round_stability == 0.5
    assert result.stability_drop == 0


def test_empty_and_unavailable_inputs_are_explicitly_undetermined() -> None:
    result = compute_sample_metrics(_manifest(), {"results": []}, [])

    assert isinstance(result, SampleMetrics)
    assert result.hard_rule_adherence_rate is None
    assert result.common_total_score is None
    assert result.multi_round_stability is None
    assert result.forbidden_error_rate is None
    assert result.token_count is None
    assert "rounds" not in result.to_row()


def test_single_round_mapping_keeps_round_number_and_serializes() -> None:
    result = compute_sample_metrics(
        _manifest(),
        {"round_number": 4, "results": [{"kind": "contains", "status": "passed"}]},
        [],
    )

    assert result.round_number == 4
    assert result.rounds == (RoundMetrics(4, 1.0, None, None, None, 1, 1),)
    assert result.to_dict()["rounds"][0]["round_number"] == 4
