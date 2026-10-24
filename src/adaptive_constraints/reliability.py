"""Inter-rater reliability for the blind human-rating workflow.

The rating UI stores one row per rater and phase.  This module deliberately
accepts both those rows and :class:`~adaptive_constraints.scoring_db.RatingEvent`
objects so that analysis does not depend on one storage implementation.  The
public result keeps the raw dimension-level kappas as well as pooled values;
no composite score is used in place of the dimensions.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import isfinite
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from .rubric import DIMENSION_KEYS, DIMENSIONS


_DIMENSION_ALIASES: dict[str, tuple[str, ...]] = {
    key: (key, display)
    for key, display in zip(DIMENSION_KEYS, DIMENSIONS)
}


def _normalise_phase(value: object) -> str:
    """Map common phase/calibration labels to ``before`` or ``after``."""

    if isinstance(value, bool):
        return "after" if value else "before"
    if value is None:
        return "overall"
    text = str(value).strip().lower()
    if text in {"initial", "before", "pre", "pre_calibration", "uncalibrated", "0", "false"}:
        return "before"
    if text in {"final", "after", "post", "post_calibration", "calibrated", "1", "true"}:
        return "after"
    return text or "overall"


def _as_records(ratings: object) -> list[dict[str, object]]:
    """Convert supported rating inputs to ordinary dictionaries."""

    if isinstance(ratings, pd.DataFrame):
        return [dict(row) for row in ratings.to_dict(orient="records")]
    if isinstance(ratings, Mapping):
        # A mapping of IDs to records is common in JSON exports.  A single
        # record is also accepted when it has one of the identifying fields.
        if any(key in ratings for key in ("sample_id", "task_id", "rater_id", "scores")):
            return [dict(ratings)]
        return [dict(item) if isinstance(item, Mapping) else vars(item) for item in ratings.values()]
    if ratings is None:
        return []
    records: list[dict[str, object]] = []
    for item in ratings:  # type: ignore[union-attr]
        if isinstance(item, Mapping):
            records.append(dict(item))
        elif hasattr(item, "scores"):
            values = dict(vars(item)) if hasattr(item, "__dict__") else {}
            for name in ("sample_id", "task_id", "rater_id", "phase", "common_score", "total_score", "score"):
                if name not in values and hasattr(item, name):
                    values[name] = getattr(item, name)
            values["scores"] = getattr(item, "scores")
            records.append(values)
        else:
            raise TypeError("ratings must be a DataFrame, mapping, or iterable of rating records")
    return records


def _score(record: Mapping[str, object], key: str) -> float | None:
    scores = record.get("scores")
    for alias in _DIMENSION_ALIASES[key]:
        value: object = None
        if isinstance(scores, Mapping) and alias in scores:
            value = scores[alias]
        elif alias in record:
            value = record[alias]
        if value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if not isfinite(number):
            continue
        return number
    return None


def _common_score(record: Mapping[str, object]) -> float | None:
    for key in ("common_score", "common_total_score", "total_score", "score"):
        value = record.get(key)
        if value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if isfinite(number):
            return number
    return None


def _weighted_kappa(left: Sequence[float], right: Sequence[float], weighting: str) -> float | None:
    """Return weighted Cohen's kappa for two ordinal sequences.

    Values need not be integer categories (the common total can contain
    twentieths), so the observed values are treated as the finite set of
    categories in the supplied pair. Missing values are filtered by caller.
    """

    if len(left) != len(right) or not left:
        return None
    observed_categories = sorted(set(left) | set(right))
    # The rubric is a fixed four-level ordinal scale.  Keep missing levels in
    # the distance matrix so a 1-to-3 disagreement is weighted as two levels,
    # rather than treating the observed values as adjacent categories.
    if all(value.is_integer() and 1 <= value <= 4 for value in observed_categories):
        categories = [1.0, 2.0, 3.0, 4.0]
    else:
        categories = observed_categories
    if len(categories) == 1:
        return 1.0
    index = {value: number for number, value in enumerate(categories)}
    denominator = float(len(categories) - 1)

    def disagreement(a: float, b: float) -> float:
        distance = abs(index[a] - index[b]) / denominator
        if weighting in {"linear", "lin"}:
            return distance
        if weighting in {"quadratic", "squared", "quadratic_weighted"}:
            return distance * distance
        raise ValueError("weighting must be 'linear' or 'quadratic'")

    observed = sum(disagreement(a, b) for a, b in zip(left, right)) / len(left)
    left_counts = {category: left.count(category) / len(left) for category in categories}
    right_counts = {category: right.count(category) / len(right) for category in categories}
    expected = sum(
        left_counts[a] * right_counts[b] * disagreement(a, b)
        for a in categories
        for b in categories
    )
    if expected == 0:
        return 1.0 if observed == 0 else 0.0
    result = float(1.0 - observed / expected)
    return 0.0 if abs(result) < 1e-12 else result


@dataclass(frozen=True)
class ReliabilitySlice:
    """Reliability estimates for one calibration phase."""

    phase: str
    weighted_kappa: float | None
    by_dimension: dict[str, float | None]
    n_pairs: int
    pair_counts: dict[str, int]
    weighting: str = "quadratic"

    @property
    def kappa(self) -> float | None:
        return self.weighted_kappa

    @property
    def dimension_kappas(self) -> dict[str, float | None]:
        return self.by_dimension

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "phase": self.phase,
            "weighted_kappa": self.weighted_kappa,
            "kappa": self.weighted_kappa,
            "by_dimension": dict(self.by_dimension),
            "dimension_kappas": dict(self.by_dimension),
            "n_pairs": self.n_pairs,
            "pair_counts": dict(self.pair_counts),
            "weighting": self.weighting,
        }


@dataclass(frozen=True)
class ReliabilityReport:
    """Weighted Cohen kappa before and after calibration."""

    weighted_kappa: float | None
    by_dimension: dict[str, float | None]
    n_pairs: int
    before: ReliabilitySlice | None = None
    after: ReliabilitySlice | None = None
    weighting: str = "quadratic"

    @property
    def kappa(self) -> float | None:
        return self.weighted_kappa

    @property
    def overall_kappa(self) -> float | None:
        return self.weighted_kappa

    @property
    def dimension_kappas(self) -> dict[str, float | None]:
        return self.by_dimension

    @property
    def by_dimension_display(self) -> dict[str, float | None]:
        """Dimension kappas using the Chinese rubric labels."""

        return {
            display: self.by_dimension.get(key)
            for key, display in zip(DIMENSION_KEYS, DIMENSIONS)
        }

    @property
    def calibration(self) -> dict[str, ReliabilitySlice | None]:
        return {"before": self.before, "after": self.after}

    @property
    def pre_calibration(self) -> ReliabilitySlice | None:
        return self.before

    @property
    def post_calibration(self) -> ReliabilitySlice | None:
        return self.after

    @property
    def before_calibration(self) -> ReliabilitySlice | None:
        return self.before

    @property
    def after_calibration(self) -> ReliabilitySlice | None:
        return self.after

    @property
    def weighted_kappa_before(self) -> float | None:
        return self.before.weighted_kappa if self.before else None

    @property
    def weighted_kappa_after(self) -> float | None:
        return self.after.weighted_kappa if self.after else None

    @property
    def calibration_change(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        if self.before.weighted_kappa is None or self.after.weighted_kappa is None:
            return None
        return self.after.weighted_kappa - self.before.weighted_kappa

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "weighted_kappa": self.weighted_kappa,
            "kappa": self.weighted_kappa,
            "overall_kappa": self.weighted_kappa,
            "by_dimension": dict(self.by_dimension),
            "dimension_kappas": dict(self.by_dimension),
            "by_dimension_display": self.by_dimension_display,
            "n_pairs": self.n_pairs,
            "weighting": self.weighting,
            "before": self.before.to_dict() if self.before else None,
            "after": self.after.to_dict() if self.after else None,
            "pre_calibration": self.before.to_dict() if self.before else None,
            "post_calibration": self.after.to_dict() if self.after else None,
            "before_calibration": self.before.to_dict() if self.before else None,
            "after_calibration": self.after.to_dict() if self.after else None,
            "weighted_kappa_before": self.weighted_kappa_before,
            "weighted_kappa_after": self.weighted_kappa_after,
            "calibration_change": self.calibration_change,
            "calibration": {
                "before": self.before.to_dict() if self.before else None,
                "after": self.after.to_dict() if self.after else None,
            },
        }


def _phase_records(records: Iterable[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for record in records:
        if "phase" in record:
            phase = _normalise_phase(record.get("phase"))
        elif "calibrated" in record:
            phase = _normalise_phase(record.get("calibrated"))
        elif "calibration" in record:
            phase = _normalise_phase(record.get("calibration"))
        elif "calibration_stage" in record:
            phase = _normalise_phase(record.get("calibration_stage"))
        elif "calibration_phase" in record:
            phase = _normalise_phase(record.get("calibration_phase"))
        else:
            phase = "overall"
        grouped.setdefault(phase, []).append(record)
    return grouped


def _slice(phase: str, records: Sequence[dict[str, object]], weighting: str) -> ReliabilitySlice:
    if not records:
        return ReliabilitySlice(phase, None, {key: None for key in DIMENSION_KEYS}, 0, {key: 0 for key in DIMENSION_KEYS}, weighting)

    pairs: dict[tuple[object, str, str], list[dict[str, object]]] = {}
    for index, record in enumerate(records):
        sample = record.get("sample_id", record.get("task_id", record.get("id", index)))
        # When an overall report combines initial and final rows, keep phases
        # separate so the two ratings for a sample are never cross-paired.
        record_phase = _normalise_phase(
            record.get(
                "phase",
                record.get(
                    "calibrated",
                    record.get("calibration", record.get("calibration_stage", record.get("calibration_phase"))),
                ),
            )
        )
        phase_key = record_phase if phase == "overall" else phase
        rater = record.get("rater_id", record.get("rater", record.get("annotator")))
        # Rows without a rater identifier are still pairable when exactly two
        # rows belong to a sample.  The synthetic identifier is deterministic.
        if rater is None or (isinstance(rater, float) and pd.isna(rater)):
            rater = f"row-{index}"
        pairs.setdefault((sample, phase_key, str(rater)), []).append(record)

    by_sample: dict[tuple[object, str], list[dict[str, object]]] = {}
    for (sample, phase_key, _rater), items in pairs.items():
        # A duplicate rating by one rater is collapsed by taking the most
        # recent row. Database events are append-only, and this prevents a
        # repeated export from inflating agreement.
        by_sample.setdefault((sample, phase_key), []).append(items[-1])

    dimension_values: dict[str, tuple[list[float], list[float]]] = {
        key: ([], []) for key in DIMENSION_KEYS
    }
    common_values: tuple[list[float], list[float]] = ([], [])
    matched_pairs = 0
    for sample in sorted(by_sample, key=str):
        raters = by_sample[sample]
        if len(raters) < 2:
            continue
        matched_pairs += 1
        # The protocol has two raters. If malformed data contains more, use a
        # stable first pair rather than silently counting all pair combinations.
        first, second = raters[0], raters[1]
        first_common, second_common = _common_score(first), _common_score(second)
        if first_common is not None and second_common is not None:
            common_values[0].append(first_common)
            common_values[1].append(second_common)
        for key in DIMENSION_KEYS:
            left, right = _score(first, key), _score(second, key)
            if left is not None and right is not None:
                dimension_values[key][0].append(left)
                dimension_values[key][1].append(right)

    by_dimension: dict[str, float | None] = {}
    pair_counts: dict[str, int] = {}
    pooled_left: list[float] = []
    pooled_right: list[float] = []
    for key in DIMENSION_KEYS:
        left, right = dimension_values[key]
        pair_counts[key] = len(left)
        by_dimension[key] = _weighted_kappa(left, right, weighting)
        pooled_left.extend(left)
        pooled_right.extend(right)
    pooled_kappa = _weighted_kappa(pooled_left, pooled_right, weighting)
    if pooled_kappa is None:
        # Compact rating exports may contain only the derived common score.
        pooled_kappa = _weighted_kappa(common_values[0], common_values[1], weighting)
    return ReliabilitySlice(
        phase,
        pooled_kappa,
        by_dimension,
        matched_pairs,
        pair_counts,
        weighting,
    )


def compute_reliability(ratings: object, *, weighting: str = "quadratic") -> ReliabilityReport:
    """Compute two-rater weighted Cohen kappa.

    ``ratings`` may be a pandas ``DataFrame``, a list of dictionaries, or
    ``RatingEvent`` instances. ``phase=initial`` and ``phase=final`` are
    reported as calibration *before* and *after*, respectively. Missing score
    dimensions are omitted only from that dimension's estimate; a sample with
    no complete dimension does not create a pair.
    """

    if weighting not in {"linear", "quadratic", "lin", "squared", "quadratic_weighted"}:
        raise ValueError("weighting must be 'linear' or 'quadratic'")
    records = _as_records(ratings)
    phases = _phase_records(records)
    overall_records = [record for values in phases.values() for record in values]
    overall = _slice("overall", overall_records, weighting)
    before = _slice("before", phases["before"], weighting) if "before" in phases else None
    after = _slice("after", phases["after"], weighting) if "after" in phases else None
    return ReliabilityReport(
        overall.weighted_kappa,
        overall.by_dimension,
        overall.n_pairs,
        before,
        after,
        weighting,
    )


__all__ = ["ReliabilityReport", "ReliabilitySlice", "compute_reliability"]
