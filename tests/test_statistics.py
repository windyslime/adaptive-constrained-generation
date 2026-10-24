from __future__ import annotations

import pandas as pd
import pytest

from adaptive_constraints.statistics import (
    compare_conditions,
    holm_correction,
    paired_permutation_pvalue,
)


def _rows() -> pd.DataFrame:
    rows = []
    for task, baseline, structured in (("t1", 0.40, 0.60), ("t2", 0.50, 0.70), ("t3", 0.60, 0.80), ("t4", 0.50, 0.70)):
        for condition, value in (("C1", baseline), ("C4", structured)):
            # Duplicate round rows are intentionally averaged by the analysis.
            for round_number in (1, 2):
                rows.append(
                    {
                        "task_id": task,
                        "condition_id": condition,
                        "model_id": "m1",
                        "round_number": round_number,
                        "rule_compliance_rate": value,
                        "common_score": (2.0 if condition == "C1" else 2.5),
                        "stability": 0.90 if condition == "C1" else 0.88,
                    }
                )
    return pd.DataFrame(rows)


def test_compare_conditions_keeps_task_pairs_and_computes_effects() -> None:
    report = compare_conditions(_rows(), "C4", ["C1"])
    rule = next(item for item in report.comparisons if item.metric == "rule_compliance_rate" and item.model_id == "m1")
    assert rule.n_pairs == 4
    assert rule.task_ids == ("t1", "t2", "t3", "t4")
    assert rule.estimate == pytest.approx(0.20)
    assert rule.ci_low == pytest.approx(rule.ci_high)
    assert rule.effect_size == float("inf")
    assert rule.p_value == pytest.approx(0.125)


def test_holm_correction_preserves_order_and_missing_values() -> None:
    assert holm_correction([0.01, 0.04, 0.2, None]) == pytest.approx([0.03, 0.08, 0.2, None])
    assert holm_correction({"a": 0.01, "b": 0.04}) == {"a": pytest.approx(0.02), "b": pytest.approx(0.04)}


def test_exact_paired_permutation_and_empty_input() -> None:
    assert paired_permutation_pvalue([1.0, 1.0, 1.0, 1.0]) == pytest.approx(0.125)
    assert paired_permutation_pvalue([]) is None


def test_validity_requires_stability_and_practical_threshold() -> None:
    report = compare_conditions(_rows(), "C4", ["C1"])
    decision = next(item for item in report.validity if item.model_id == "m1")
    assert decision.practical_improvement
    assert decision.stability_ok
    # Four identical task differences are not significant after Holm correction.
    assert not decision.significant
    assert not decision.valid


def test_empty_and_missing_metrics_are_explicit() -> None:
    empty = compare_conditions([], "C4", ["C1"])
    assert empty.comparisons == ()
    with pytest.raises(ValueError, match="task_id"):
        compare_conditions(pd.DataFrame([{"condition_id": "C1", "rule_compliance_rate": 1.0}]), "C4", ["C1"])
    missing = pd.DataFrame([
        {"task_id": "t1", "condition_id": "C1", "rule_compliance_rate": None},
        {"task_id": "t1", "condition_id": "C4", "rule_compliance_rate": None},
    ])
    result = compare_conditions(missing, "C4", ["C1"])
    assert result.comparisons[0].n_pairs == 0
    assert result.comparisons[0].estimate is None
