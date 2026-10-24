"""Deterministic figures for experiment reports.

The statistical layer intentionally keeps its report object small and
serialisable.  This module therefore accepts both a ``StatisticalReport``
instance and plain mappings/data frames.  It extracts any tabular rows that
are present and renders a fixed set of figures without mutating the report.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def _value(value: Any) -> Any:
    """Read an attribute or mapping key without requiring one report class."""

    if isinstance(value, pd.DataFrame):
        return {"metrics": value.to_dict(orient="records")}
    if isinstance(value, Mapping):
        return value
    if hasattr(value, "model_dump"):
        try:
            dumped = value.model_dump(mode="json")
            if isinstance(dumped, Mapping):
                return dumped
        except Exception:  # pragma: no cover - defensive for third-party models
            pass
    if hasattr(value, "to_dict"):
        try:
            dumped = value.to_dict()
            if isinstance(dumped, Mapping):
                return dumped
        except Exception:  # pragma: no cover - defensive for third-party models
            pass
    if hasattr(value, "__dict__"):
        return vars(value)
    return {}


def _as_records(report: Any) -> list[dict[str, Any]]:
    """Extract metric rows from common StatisticalReport representations."""

    if isinstance(report, pd.DataFrame):
        return report.to_dict(orient="records")
    data = _value(report)
    candidates: list[Any] = []
    for key in (
        "metrics",
        "sample_metrics",
        "metric_rows",
        "rows",
        "samples",
        "observations",
        "data",
        "records",
    ):
        candidate = data.get(key) if isinstance(data, Mapping) else None
        if candidate is not None:
            candidates.append(candidate)
    # Some reports call the per-sample table ``metrics_frame``.
    for key in ("metrics_frame", "table", "dataframe"):
        candidate = data.get(key) if isinstance(data, Mapping) else None
        if candidate is not None:
            candidates.append(candidate)
    # A StatisticalReport exposes comparisons rather than sample rows.  Turn
    # each estimate into a small condition-level row so direct calls to
    # ``render_figures(statistical_report, ...)`` remain useful.
    comparisons = data.get("comparisons", data.get("estimates", data.get("results"))) if isinstance(data, Mapping) else None
    if isinstance(comparisons, Sequence) and not isinstance(comparisons, (str, bytes)):
        converted: list[dict[str, Any]] = []
        for item in comparisons:
            row = _value(item)
            if not row:
                continue
            metric = str(row.get("metric", "metric"))
            converted.append(
                {
                    "condition_id": row.get("baseline_id", row.get("condition_id", "")),
                    "model_id": row.get("model_id", "pooled"),
                    metric: row.get("estimate", row.get("difference")),
                }
            )
        if converted:
            candidates.append(converted)
    for candidate in candidates:
        if isinstance(candidate, pd.DataFrame):
            return candidate.to_dict(orient="records")
        if isinstance(candidate, Mapping):
            # A mapping keyed by task/sample ID is common for serialised rows.
            if all(isinstance(item, Mapping) for item in candidate.values()):
                rows: list[dict[str, Any]] = []
                for key, item in candidate.items():
                    row = dict(item)
                    row.setdefault("task_id", key)
                    rows.append(row)
                return rows
            return [dict(candidate)]
        if isinstance(candidate, Sequence) and not isinstance(candidate, (str, bytes)):
            rows = []
            for item in candidate:
                if isinstance(item, Mapping):
                    row = dict(item)
                    nested_rounds = row.pop("rounds", None)
                    if isinstance(nested_rounds, Sequence) and not isinstance(nested_rounds, (str, bytes)):
                        parent = {key: value for key, value in row.items()}
                        for round_item in nested_rounds:
                            if isinstance(round_item, Mapping):
                                expanded = dict(parent)
                                expanded.update(round_item)
                                rows.append(expanded)
                            elif _value(round_item):
                                expanded = dict(parent)
                                expanded.update(_value(round_item))
                                rows.append(expanded)
                    else:
                        rows.append(row)
                else:
                    item_data = _value(item)
                    if item_data:
                        rows.append(dict(item_data))
            if rows:
                return rows
    return []


def _as_summary(report: Any) -> list[dict[str, Any]]:
    """Extract condition/comparison rows when there is no sample table."""

    data = _value(report)
    for key in ("comparisons", "condition_summary", "summaries", "estimates", "results"):
        candidate = data.get(key) if isinstance(data, Mapping) else None
        if isinstance(candidate, pd.DataFrame):
            return candidate.to_dict(orient="records")
        if isinstance(candidate, Mapping):
            if all(isinstance(item, Mapping) for item in candidate.values()):
                return [dict(item, condition_id=key) if "condition_id" not in item else dict(item) for key, item in candidate.items()]
            return [dict(candidate)]
        if isinstance(candidate, Sequence) and not isinstance(candidate, (str, bytes)):
            result: list[dict[str, Any]] = []
            for item in candidate:
                if isinstance(item, Mapping):
                    result.append(dict(item))
                elif _value(item):
                    result.append(dict(_value(item)))
            if result:
                return result
    return []


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _metric_column(frame: pd.DataFrame, names: Sequence[str]) -> str | None:
    for name in names:
        if name in frame.columns:
            return name
    lowered = {str(column).lower(): str(column) for column in frame.columns}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _group_mean(frame: pd.DataFrame, metric_names: Sequence[str], group: str = "condition_id") -> pd.DataFrame:
    column = _metric_column(frame, metric_names)
    if column is None or group not in frame.columns:
        return pd.DataFrame()
    values = pd.to_numeric(frame[column], errors="coerce")
    work = frame.assign(_value=values).dropna(subset=["_value"])
    if work.empty:
        return pd.DataFrame()
    return work.groupby(group, dropna=False, sort=True)["_value"].mean().reset_index()


def _figure_path(destination: Path, stem: str) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    return destination / f"{stem}.png"


def _save_bar(grouped: pd.DataFrame, path: Path, title: str, ylabel: str) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=120)
    if grouped.empty:
        ax.text(0.5, 0.5, "No estimable data", ha="center", va="center")
        ax.set_axis_off()
    else:
        labels = grouped.iloc[:, 0].astype(str).tolist()
        values = grouped.iloc[:, 1].astype(float).tolist()
        ax.bar(labels, values, color="#386cb0", width=0.65)
        ax.set_ylabel(ylabel)
        ax.set_ylim(bottom=min(0.0, min(values) * 1.1))
        ax.tick_params(axis="x", rotation=25)
        ax.grid(axis="y", alpha=0.25)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, format="png", dpi=120, metadata={"Date": None})
    plt.close(fig)


def _save_line(frame: pd.DataFrame, path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=120)
    condition_col = _metric_column(frame, ("condition_id", "condition", "workflow"))
    round_col = _metric_column(frame, ("round_number", "round", "round_no"))
    metric_col = _metric_column(frame, ("hard_rule_adherence_rate", "hard_rule_rate", "rule_adherence", "rule_compliance", "hard_rule_compliance"))
    if condition_col and round_col and metric_col:
        work = frame.copy()
        work[round_col] = pd.to_numeric(work[round_col], errors="coerce")
        work[metric_col] = pd.to_numeric(work[metric_col], errors="coerce")
        work = work.dropna(subset=[round_col, metric_col])
        for condition, rows in work.groupby(condition_col, sort=True):
            curve = rows.groupby(round_col, sort=True)[metric_col].mean()
            ax.plot(curve.index, curve.values, marker="o", linewidth=1.8, label=str(condition))
        if len(ax.lines):
            ax.legend(title="Condition")
        ax.set_xlabel("Round")
        ax.set_ylabel("Rule adherence")
        ax.set_ylim(-0.02, 1.02)
        ax.grid(alpha=0.25)
    else:
        ax.text(0.5, 0.5, "No round-level data", ha="center", va="center")
        ax.set_axis_off()
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, format="png", dpi=120, metadata={"Date": None})
    plt.close(fig)


def _save_error(frame: pd.DataFrame, path: Path) -> None:
    possible = {
        "Forbidden errors": ("forbidden_error_rate", "forbidden_rate", "禁用项错误率"),
        "Fact boundary": ("fact_boundary_rate", "fact_overreach_rate", "事实越界率"),
        "Missing fields": ("missing_field_rate", "key_field_missing_rate", "关键字段缺失率"),
    }
    rows: list[tuple[str, float]] = []
    for label, names in possible.items():
        column = _metric_column(frame, names)
        if column:
            value = pd.to_numeric(frame[column], errors="coerce").mean()
            if pd.notna(value):
                rows.append((label, float(value)))
    grouped = pd.DataFrame(rows, columns=["metric", "value"])
    _save_bar(grouped, path, "Auxiliary error rates", "Rate")


def _save_cost(frame: pd.DataFrame, path: Path) -> None:
    rows: list[tuple[str, float]] = []
    for label, names in (
        ("Tokens", ("token", "tokens", "token_count", "total_tokens")),
        ("Response time (ms)", ("response_time_ms", "elapsed_ms", "latency_ms")),
        ("Check time (ms)", ("check_time_ms", "check_elapsed_ms")),
    ):
        column = _metric_column(frame, names)
        if column:
            value = pd.to_numeric(frame[column], errors="coerce").mean()
            if pd.notna(value):
                rows.append((label, float(value)))
    _save_bar(pd.DataFrame(rows, columns=["metric", "value"]), path, "Resource use", "Mean")


def render_figures(report: Any, destination: Path) -> list[Path]:
    """Render deterministic PNG figures and return their paths.

    Five files are written so a report can show primary workflow comparisons,
    model stratification, round drift, error classes, and resource use.  An
    empty report still gets valid placeholder PNGs, which keeps downstream
    report generation predictable for incomplete or fixture datasets.
    """

    destination = Path(destination)
    records = _as_records(report)
    summary = _as_summary(report)
    frame = pd.DataFrame(records)
    if frame.empty and summary:
        frame = pd.DataFrame(summary)
    outputs: list[Path] = []

    primary = _group_mean(frame, ("hard_rule_adherence_rate", "hard_rule_rate", "rule_adherence", "rule_compliance", "硬性规则遵守率"))
    if primary.empty:
        primary = _group_mean(frame, ("common_total_score", "common_score", "human_quality_score", "人工表达质量共同总分", "quality_score"))
    outputs.append(_figure_path(destination, "workflow_comparison"))
    _save_bar(primary, outputs[-1], "Workflow comparison", "Mean primary metric")

    model_group = _group_mean(frame, ("hard_rule_adherence_rate", "hard_rule_rate", "rule_adherence", "common_total_score", "common_score", "quality_score"), "model_id")
    outputs.append(_figure_path(destination, "model_comparison"))
    _save_bar(model_group, outputs[-1], "Model comparison", "Mean metric")

    outputs.append(_figure_path(destination, "round_stability"))
    _save_line(frame, outputs[-1], "Round-to-round stability")

    outputs.append(_figure_path(destination, "error_classes"))
    _save_error(frame, outputs[-1])

    outputs.append(_figure_path(destination, "resource_use"))
    _save_cost(frame, outputs[-1])
    return outputs


__all__ = ["render_figures"]
