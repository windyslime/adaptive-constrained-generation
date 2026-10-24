"""Paired statistical comparisons for experiment outcomes.

The experiment randomises conditions within a task. Consequently all
comparisons are paired by ``task_id`` (and by ``model_id`` for model-specific
estimates), while repeated rounds/repetitions are averaged only after pairing
keys have been retained. Raw metric columns are never collapsed into a single
composite score.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.stats import t


_META_COLUMNS = {
    "task_id", "sample_id", "run_id", "model_id", "condition_id", "round_number",
    "round", "repetition", "category", "difficulty", "id",
}

_METRIC_ALIASES: dict[str, str] = {
    "rule_compliance_rate": "rule_compliance_rate",
    "hard_rule_compliance_rate": "rule_compliance_rate",
    "hard_rule_rate": "rule_compliance_rate",
    "rule_rate": "rule_compliance_rate",
    "hard_rule_adherence": "rule_compliance_rate",
    "hard_rule_adherence_rate": "rule_compliance_rate",
    "硬性规则遵守率": "rule_compliance_rate",
    "硬性规则通过率": "rule_compliance_rate",
    "common_score": "common_score",
    "human_common_score": "common_score",
    "human_total_score": "common_score",
    "common_total_score": "common_score",
    "expression_quality_score": "common_score",
    "人工表达质量共同总分": "common_score",
    "人工总分": "common_score",
    "stability": "stability",
    "multi_round_stability": "stability",
    "stability_change": "stability",
    "multi_round_stability_rate": "stability",
    "multi_round_rule_compliance_rate": "stability",
    "多轮稳定性": "stability",
    "forbidden_error_rate": "forbidden_error_rate",
    "disabled_item_error_rate": "forbidden_error_rate",
    "禁用项错误率": "forbidden_error_rate",
    "fact_overreach_rate": "fact_overreach_rate",
    "fact_boundary_error_rate": "fact_overreach_rate",
    "事实越界率": "fact_overreach_rate",
    "missing_key_field_rate": "missing_key_field_rate",
    "key_field_missing_rate": "missing_key_field_rate",
    "关键字段缺失率": "missing_key_field_rate",
    "rework_count": "rework_count",
    "rework": "rework_count",
    "返工次数": "rework_count",
    "tokens": "tokens",
    "token": "tokens",
    "total_tokens": "tokens",
    "token_count": "tokens",
    "token用量": "tokens",
    "响应token": "tokens",
    "response_time": "response_time",
    "response_time_ms": "response_time",
    "latency": "response_time",
    "elapsed_time": "response_time",
    "response_seconds": "response_time",
    "响应时间": "response_time",
    "check_time": "check_time",
    "check_time_ms": "check_time",
    "check_duration": "check_time",
    "检查耗时": "check_time",
}


def _canonical_metric(name: object) -> str:
    text = str(name).strip()
    lowered = text.lower().replace("-", "_").replace(" ", "_")
    return _METRIC_ALIASES.get(text, _METRIC_ALIASES.get(lowered, lowered))


def _as_frame(metrics: object) -> pd.DataFrame:
    if isinstance(metrics, pd.DataFrame):
        return metrics.copy()
    if isinstance(metrics, Mapping):
        if any(key in metrics for key in ("task_id", "condition_id", "model_id")):
            return pd.DataFrame([dict(metrics)])
        # Also accept pandas' column-oriented ``DataFrame.to_dict()`` shape.
        if metrics and all(isinstance(value, (list, tuple, np.ndarray, pd.Series)) for value in metrics.values()):
            return pd.DataFrame(metrics)
        return pd.DataFrame(list(metrics.values()))
    if metrics is None:
        return pd.DataFrame()
    return pd.DataFrame(list(metrics))


def _task_column(frame: pd.DataFrame) -> str:
    for name in ("task_id", "sample_id", "task", "id"):
        if name in frame.columns:
            return name
    raise ValueError("metrics must contain a task_id (or sample_id) column for pairing")


def _metric_columns(frame: pd.DataFrame) -> dict[str, str]:
    selected: dict[str, str] = {}
    known_metrics = set(_METRIC_ALIASES.values())
    for column in frame.columns:
        if column in _META_COLUMNS or column in {"task", "condition", "model"}:
            continue
        canonical = _canonical_metric(column)
        values = pd.to_numeric(frame[column], errors="coerce")
        # Keep recognised metric columns even when a fixture contains only
        # missing values; the report can then say ``n_pairs=0`` explicitly.
        if values.notna().any() or canonical in known_metrics:
            selected.setdefault(canonical, column)
    for canonical in list(selected):
        if canonical in frame.columns:
            selected[canonical] = canonical
    return selected


def _finite_values(values: Sequence[object]) -> list[float]:
    result: list[float] = []
    for value in values:
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if isfinite(number):
            result.append(number)
    return result


def _paired_summary(values: Sequence[float], *, confidence: float = 0.95) -> tuple[float | None, float | None, float | None, float | None]:
    data = np.asarray(_finite_values(values), dtype=float)
    n = int(data.size)
    if n == 0:
        return None, None, None, None
    estimate = float(data.mean())
    if n == 1:
        return estimate, estimate, estimate, None
    standard_deviation = float(data.std(ddof=1))
    # Decimal inputs such as 0.6 - 0.4 can leave a sub-ulp residual in the
    # sample standard deviation even though every paired difference is equal.
    if standard_deviation <= 1e-12:
        effect_size = 0.0 if estimate == 0 else (float("inf") if estimate > 0 else float("-inf"))
        return estimate, estimate, estimate, effect_size
    critical = float(t.ppf((1 + confidence) / 2, n - 1))
    margin = critical * standard_deviation / sqrt(n)
    return estimate, estimate - margin, estimate + margin, estimate / standard_deviation


def paired_permutation_pvalue(values: Sequence[float], *, max_exact: int = 16, seed: int = 0) -> float | None:
    """Two-sided paired sign-permutation p-value."""

    data = np.asarray(_finite_values(values), dtype=float)
    if data.size == 0:
        return None
    observed = abs(float(data.mean()))
    if observed == 0:
        return 1.0
    if data.size <= max_exact:
        count = 0
        total = 1 << int(data.size)
        for mask in range(total):
            signs = np.array([1.0 if (mask >> i) & 1 else -1.0 for i in range(data.size)])
            if abs(float(np.mean(data * signs))) + 1e-12 >= observed:
                count += 1
        return float(count / total)
    rng = np.random.default_rng(seed)
    draws = 20_000
    signs = rng.choice(np.array([-1.0, 1.0]), size=(draws, data.size))
    permuted = np.abs((signs * data).mean(axis=1))
    return float((int(np.count_nonzero(permuted + 1e-12 >= observed)) + 1) / (draws + 1))


def paired_confidence_interval(values: Sequence[float], *, confidence: float = 0.95) -> tuple[float | None, float | None]:
    """Return a paired-mean Student-t confidence interval."""

    _estimate, low, high, _effect = _paired_summary(values, confidence=confidence)
    return low, high


def paired_effect_size(values: Sequence[float]) -> float | None:
    """Return Cohen's dz for paired differences."""

    _estimate, _low, _high, effect = _paired_summary(values)
    return effect


def holm_correction(pvalues: Sequence[float | None] | Mapping[object, float | None]) -> list[float | None] | dict[object, float | None]:
    """Apply Holm's step-down family-wise error correction."""

    is_mapping = isinstance(pvalues, Mapping)
    keys = list(pvalues.keys()) if is_mapping else list(range(len(pvalues)))  # type: ignore[arg-type]
    raw = [pvalues[key] for key in keys] if is_mapping else list(pvalues)  # type: ignore[index]
    valid = [(index, float(value)) for index, value in enumerate(raw) if value is not None and isfinite(float(value))]
    valid.sort(key=lambda item: item[1])
    adjusted = [None] * len(raw)
    previous = 0.0
    count = len(valid)
    for rank, (index, value) in enumerate(valid):
        candidate = min(1.0, (count - rank) * max(0.0, value))
        candidate = max(previous, candidate)
        adjusted[index] = candidate
        previous = candidate
    if is_mapping:
        return {key: adjusted[index] for index, key in enumerate(keys)}
    return adjusted


holm_adjust = holm_correction
adjust_pvalues_holm = holm_correction


@dataclass(frozen=True)
class MetricComparison:
    baseline_id: str
    structured_id: str
    metric: str
    model_id: str
    n_pairs: int
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    effect_size: float | None
    p_value: float | None
    adjusted_p_value: float | None = None
    significant: bool = False
    task_ids: tuple[str, ...] = ()
    structured_values: tuple[float, ...] = ()
    baseline_values: tuple[float, ...] = ()

    @property
    def difference(self) -> float | None:
        return self.estimate

    @property
    def confidence_interval(self) -> tuple[float | None, float | None]:
        return self.ci_low, self.ci_high

    @property
    def corrected_p_value(self) -> float | None:
        return self.adjusted_p_value

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "baseline_id": self.baseline_id,
            "structured_id": self.structured_id,
            "metric": self.metric,
            "model_id": self.model_id,
            "scope": self.model_id,
            "n_pairs": self.n_pairs,
            "estimate": self.estimate,
            "difference": self.estimate,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "confidence_interval": [self.ci_low, self.ci_high],
            "effect_size": self.effect_size,
            "p_value": self.p_value,
            "adjusted_p_value": self.adjusted_p_value,
            "corrected_p_value": self.adjusted_p_value,
            "significant": self.significant,
            "task_ids": list(self.task_ids),
            "structured_values": list(self.structured_values),
            "baseline_values": list(self.baseline_values),
        }


@dataclass(frozen=True)
class ValidityDecision:
    baseline_id: str
    model_id: str
    significant: bool
    rule_rate_improved: bool | None
    score_improved: bool | None
    practical_improvement: bool
    stability_ok: bool | None
    valid: bool
    reason: str = ""

    @property
    def statistically_significant(self) -> bool:
        return self.significant

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "baseline_id": self.baseline_id,
            "model_id": self.model_id,
            "significant": self.significant,
            "statistically_significant": self.significant,
            "rule_rate_improved": self.rule_rate_improved,
            "score_improved": self.score_improved,
            "practical_improvement": self.practical_improvement,
            "stability_ok": self.stability_ok,
            "valid": self.valid,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class StatisticalReport:
    structured_id: str
    baseline_ids: tuple[str, ...]
    comparisons: tuple[MetricComparison, ...]
    validity: tuple[ValidityDecision, ...]
    alpha: float = 0.05

    @property
    def estimates(self) -> tuple[MetricComparison, ...]:
        return self.comparisons

    @property
    def results(self) -> tuple[MetricComparison, ...]:
        return self.comparisons

    @property
    def condition_comparisons(self) -> tuple[MetricComparison, ...]:
        return self.comparisons

    @property
    def adjusted_p_values(self) -> tuple[float | None, ...]:
        return tuple(item.adjusted_p_value for item in self.comparisons)

    @property
    def valid(self) -> bool:
        return any(item.valid for item in self.validity)

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame([item.to_dict() for item in self.comparisons])

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def to_dict(self) -> dict[str, object]:
        return {
            "structured_id": self.structured_id,
            "baseline_ids": list(self.baseline_ids),
            "alpha": self.alpha,
            "comparisons": [item.to_dict() for item in self.comparisons],
            "validity": [item.to_dict() for item in self.validity],
            "valid": self.valid,
        }


def _aggregate(frame: pd.DataFrame, task_column: str, metric_columns: Mapping[str, str]) -> pd.DataFrame:
    group_columns = [task_column, "condition_id"]
    frame = frame.copy()
    frame[task_column] = frame[task_column].astype(str)
    frame["condition_id"] = frame["condition_id"].astype(str)
    for canonical, source in metric_columns.items():
        frame[canonical] = pd.to_numeric(frame[source], errors="coerce")
    return frame.groupby(group_columns, dropna=False, as_index=False)[list(metric_columns)].mean(numeric_only=True)


def _pairs_for_scope(frame: pd.DataFrame, task_column: str, metric: str, structured_id: str, baseline_id: str, model_id: str | None) -> tuple[list[str], list[float], list[float]]:
    scoped = frame if model_id is None else frame[frame["model_id"].astype(str) == model_id]
    if scoped.empty:
        return [], [], []
    aggregated = _aggregate(scoped, task_column, {metric: metric})
    structured = aggregated[aggregated["condition_id"] == str(structured_id)][[task_column, metric]].rename(columns={metric: "structured"})
    baseline = aggregated[aggregated["condition_id"] == str(baseline_id)][[task_column, metric]].rename(columns={metric: "baseline"})
    merged = structured.merge(baseline, on=task_column, how="inner").dropna(subset=["structured", "baseline"])
    return (
        [str(value) for value in merged[task_column].tolist()],
        [float(value) for value in merged["structured"].tolist()],
        [float(value) for value in merged["baseline"].tolist()],
    )


def _validity_for(comparisons: Sequence[MetricComparison], baseline_id: str, model_id: str, alpha: float) -> ValidityDecision:
    selected = [item for item in comparisons if item.baseline_id == baseline_id and item.model_id == model_id]
    by_metric = {item.metric: item for item in selected}
    primary = [by_metric[name] for name in ("rule_compliance_rate", "common_score") if name in by_metric]
    significant = any(item.adjusted_p_value is not None and item.adjusted_p_value < alpha for item in primary)

    def _improved(item: MetricComparison | None, threshold: float, percent_threshold: float) -> bool | None:
        if item is None or item.estimate is None:
            return None
        scale = max([abs(value) for value in (*item.structured_values, *item.baseline_values)] or [0.0])
        return item.estimate >= (percent_threshold if scale > 1.0 else threshold)

    # Rates are normally represented in [0, 1], but accept percentage-point
    # exports as well.  Human quality remains on the 1--4 common scale, so its
    # practical threshold is always 0.4 points.
    rule_improved = _improved(by_metric.get("rule_compliance_rate"), 0.10, 10.0)
    score_improved = _improved(by_metric.get("common_score"), 0.40, 0.40)
    practical = bool(rule_improved or score_improved)
    stability_item = by_metric.get("stability")
    if stability_item is None or stability_item.estimate is None:
        stability_ok: bool | None = None
    else:
        scale = max([abs(value) for value in (*stability_item.structured_values, *stability_item.baseline_values)] or [0.0])
        # Stability is a pre-registered property of the structured workflow
        # itself: assess its round-to-round change rather than the difference
        # between structured and baseline changes. A badly drifting baseline
        # must not make a drifting structured workflow appear valid.
        structured_stability = float(np.mean(stability_item.structured_values)) if stability_item.structured_values else None
        stability_ok = (
            structured_stability is not None
            and structured_stability >= (-5.0 if scale > 1.0 else -0.05)
        )
    valid = significant and practical and stability_ok is not False and stability_ok is not None
    if not primary:
        reason = "no primary metric available"
    elif not significant:
        reason = "primary difference is not statistically significant"
    elif not practical:
        reason = "practical threshold is not met"
    elif stability_ok is None:
        reason = "stability could not be assessed"
    elif not stability_ok:
        reason = "multi-round stability dropped beyond 5 percentage points"
    else:
        reason = "all pre-registered validity criteria are met"
    return ValidityDecision(baseline_id, model_id, significant, rule_improved, score_improved, practical, stability_ok, valid, reason)


def compare_conditions(metrics: object, structured_id: str, baseline_ids: list[str], *, alpha: float = 0.05, confidence: float = 0.95) -> StatisticalReport:
    """Compare a structured workflow to each baseline using task pairing."""

    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between 0 and 1")
    if not baseline_ids:
        raise ValueError("baseline_ids must contain at least one condition")
    frame = _as_frame(metrics)
    if frame.empty:
        return StatisticalReport(str(structured_id), tuple(str(item) for item in baseline_ids), (), (), alpha)
    task_column = _task_column(frame)
    condition_column = "condition_id" if "condition_id" in frame.columns else "condition"
    if condition_column not in frame.columns:
        raise ValueError("metrics must contain condition_id")
    if condition_column != "condition_id":
        frame = frame.rename(columns={condition_column: "condition_id"})
    had_model_column = "model_id" in frame.columns
    if not had_model_column:
        frame["model_id"] = "all"
    frame["model_id"] = frame["model_id"].fillna("all").astype(str)
    metric_columns = _metric_columns(frame)
    if not metric_columns:
        raise ValueError("metrics must contain at least one numeric metric column")
    for canonical, source in metric_columns.items():
        if canonical not in frame.columns:
            frame[canonical] = frame[source]

    model_ids = sorted(set(frame["model_id"].astype(str))) if had_model_column else []
    scopes = [*model_ids, "pooled"]
    comparisons: list[MetricComparison] = []
    structured_text = str(structured_id)
    for baseline in baseline_ids:
        baseline_text = str(baseline)
        for scope in scopes:
            for metric in metric_columns:
                task_ids, structured_values, baseline_values = _pairs_for_scope(
                    frame, task_column, metric, structured_text, baseline_text, None if scope == "pooled" else scope,
                )
                differences = [left - right for left, right in zip(structured_values, baseline_values)]
                estimate, ci_low, ci_high, effect_size = _paired_summary(differences, confidence=confidence)
                comparisons.append(MetricComparison(
                    baseline_text, structured_text, metric, scope, len(differences), estimate,
                    ci_low, ci_high, effect_size, paired_permutation_pvalue(differences), None,
                    False, tuple(task_ids), tuple(structured_values), tuple(baseline_values),
                ))

    corrected = holm_correction([item.p_value for item in comparisons])
    final_comparisons = []
    for item, corrected_value in zip(comparisons, corrected):  # type: ignore[arg-type]
        final_comparisons.append(MetricComparison(
            item.baseline_id, item.structured_id, item.metric, item.model_id, item.n_pairs,
            item.estimate, item.ci_low, item.ci_high, item.effect_size, item.p_value,
            corrected_value, corrected_value is not None and corrected_value < alpha,
            item.task_ids, item.structured_values, item.baseline_values,
        ))
    comparisons = final_comparisons
    validity = tuple(
        _validity_for(comparisons, str(baseline), scope, alpha)
        for baseline in baseline_ids for scope in scopes
    )
    return StatisticalReport(structured_text, tuple(str(item) for item in baseline_ids), tuple(comparisons), validity, alpha)


__all__ = [
    "MetricComparison", "StatisticalReport", "ValidityDecision", "adjust_pvalues_holm",
    "compare_conditions", "holm_adjust", "holm_correction", "paired_confidence_interval",
    "paired_effect_size", "paired_permutation_pvalue",
]
