from __future__ import annotations

import pandas as pd

from adaptive_constraints.reliability import compute_reliability
from adaptive_constraints.rubric import DIMENSION_KEYS


def _scores(value: int) -> dict[str, int]:
    return {key: value for key in DIMENSION_KEYS}


def test_weighted_kappa_is_one_for_identical_raters() -> None:
    rows = [
        {"sample_id": "s1", "rater_id": "r1", "phase": "initial", "scores": _scores(3)},
        {"sample_id": "s1", "rater_id": "r2", "phase": "initial", "scores": _scores(3)},
    ]
    report = compute_reliability(rows)
    assert report.weighted_kappa == 1.0
    assert report.before is not None
    assert report.before.n_pairs == 1
    assert all(value == 1.0 for value in report.before.by_dimension.values())


def test_calibration_before_and_after_are_separate() -> None:
    rows = []
    for phase, first, second in (("initial", 2, 2), ("final", 2, 4)):
        rows.extend(
            [
                {"sample_id": "s1", "rater_id": "r1", "phase": phase, "scores": _scores(first)},
                {"sample_id": "s1", "rater_id": "r2", "phase": phase, "scores": _scores(second)},
            ]
        )
    report = compute_reliability(pd.DataFrame(rows))
    assert report.before is not None and report.after is not None
    assert report.before.weighted_kappa == 1.0
    assert report.after.weighted_kappa == 0.0
    assert report.calibration_change == -1.0


def test_missing_dimension_does_not_create_a_dimension_pair() -> None:
    rows = [
        {"sample_id": "s1", "rater_id": "r1", "scores": {"task_completion": 3}},
        {"sample_id": "s1", "rater_id": "r2", "scores": {"task_completion": 4}},
    ]
    report = compute_reliability(rows)
    assert report.by_dimension["task_completion"] == 0.0
    assert report.by_dimension["structure_clarity"] is None
    assert report.n_pairs == 1


def test_duplicate_rating_by_one_rater_is_collapsed() -> None:
    rows = [
        {"sample_id": "s1", "rater_id": "r1", "scores": _scores(1)},
        {"sample_id": "s1", "rater_id": "r1", "scores": _scores(4)},
        {"sample_id": "s1", "rater_id": "r2", "scores": _scores(4)},
    ]
    report = compute_reliability(rows)
    assert report.n_pairs == 1
    assert report.weighted_kappa == 1.0
