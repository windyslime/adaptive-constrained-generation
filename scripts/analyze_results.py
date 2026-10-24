"""Build reproducible tables, statistics, figures, and a Markdown report.

The command consumes the append-only manifest written by ``runner`` and the
SQLite rating database.  It deliberately keeps one row per run/task/model /
condition and leaves all original metrics visible in the CSV and JSON output.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from adaptive_constraints.plots import render_figures


def _json_default(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        try:
            return value.to_dict()
        except Exception:  # pragma: no cover - defensive for third-party classes
            pass
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump(mode="json")
        except Exception:  # pragma: no cover
            pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # pragma: no cover
            pass
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (set, tuple)):
        return list(value)
    return str(value)


def _json_safe(value: Any) -> Any:
    """Convert non-finite numbers to JSON ``null`` recursively."""

    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "model_dump"):
        try:
            dumped = value.model_dump(mode="json")
            if isinstance(dumped, Mapping):
                return dict(dumped)
        except Exception:  # pragma: no cover
            pass
    if hasattr(value, "to_dict"):
        try:
            dumped = value.to_dict()
            if isinstance(dumped, Mapping):
                return dict(dumped)
        except Exception:  # pragma: no cover
            pass
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    return {}


def _read_json_document(path: Path) -> Any:
    try:
        if path.suffix.lower() == ".jsonl":
            return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        text = path.read_text(encoding="utf-8")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # ``artifacts.append_manifest`` uses JSONL despite the historical
            # ``manifest.json`` filename.  Recover line records before giving
            # up on the document.
            records = [json.loads(line) for line in text.splitlines() if line.strip()]
            return records
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _manifest_rows(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL/SQLite manifest and return the latest row per run."""

    path = Path(path)
    original_dir = path if path.is_dir() else None
    if original_dir is not None:
        sqlite_path = original_dir / "manifest.sqlite3"
        json_path = original_dir / "manifest.json"
        path = sqlite_path if sqlite_path.exists() else json_path
    rows: list[dict[str, Any]] = []
    if path.suffix.lower() in {".sqlite", ".sqlite3", ".db"} and path.exists():
        try:
            with sqlite3.connect(path) as connection:
                connection.row_factory = sqlite3.Row
                table = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='manifest_records'"
                ).fetchone()
                if table:
                    for row in connection.execute("SELECT record_json FROM manifest_records ORDER BY id"):
                        try:
                            value = json.loads(row[0])
                        except (TypeError, json.JSONDecodeError):
                            continue
                        if isinstance(value, Mapping):
                            rows.append(dict(value))
        except sqlite3.Error:
            rows = []
    if not rows and path.exists():
        value = _read_json_document(path)
        if isinstance(value, Mapping):
            nested = value.get("records", value.get("manifest", value))
            value = nested
            if isinstance(value, Mapping):
                rows.append(dict(value))
                value = None
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            rows.extend(dict(item) for item in value if isinstance(item, Mapping))
    # A run directory can be supplied directly, or its parent may contain
    # one manifest per run.  These records are useful when no global index is
    # available (a common fixture layout).
    if not rows and original_dir is not None:
        for child in sorted(original_dir.iterdir()):
            candidate = child / "manifest.json"
            if candidate.exists():
                nested = _read_json_document(candidate)
                if isinstance(nested, Sequence):
                    rows.extend(dict(item) for item in nested if isinstance(item, Mapping))
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        run_id = str(row.get("run_id", row.get("sample_id", "")))
        if run_id:
            latest[run_id] = row
    return list(latest.values())


def _ratings_rows(path: Path | Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    if isinstance(path, Sequence) and not isinstance(path, (str, bytes, Path)):
        return [dict(item) for item in path if isinstance(item, Mapping)]
    if path is None or not Path(path).exists():
        return []
    path = Path(path)
    rows: list[dict[str, Any]] = []
    if path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
        try:
            with sqlite3.connect(path) as connection:
                connection.row_factory = sqlite3.Row
                query = (
                    "SELECT event_id, sample_id, rater_id, phase, scores_json, notes, "
                    "common_score, created_at FROM rating_events ORDER BY event_id"
                )
                for row in connection.execute(query):
                    item = dict(row)
                    try:
                        scores = json.loads(item.pop("scores_json") or "{}")
                    except (TypeError, json.JSONDecodeError):
                        scores = {}
                    if isinstance(scores, Mapping):
                        item["scores"] = dict(scores)
                        item.update(scores)
                    rows.append(item)
            return rows
        except sqlite3.Error:
            return []
    if path.suffix.lower() == ".csv":
        try:
            with path.open(encoding="utf-8", newline="") as stream:
                return [dict(row) for row in csv.DictReader(stream)]
        except (OSError, UnicodeDecodeError):
            return []
    value = _read_json_document(path)
    if isinstance(value, Mapping):
        value = value.get("ratings", value.get("events", value))
        if isinstance(value, Mapping):
            return [dict(value)]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [dict(item) for item in value if isinstance(item, Mapping)]
    return []


def _run_directory(manifest_path: Path, run_id: str) -> Path | None:
    path = Path(manifest_path)
    root = path if path.is_dir() else path.parent
    direct = root / run_id
    if direct.is_dir():
        return direct
    if root.name == run_id and root.is_dir():
        return root
    for candidate in root.rglob("manifest.json"):
        if candidate.parent.name == run_id:
            return candidate.parent
    return None


def _round_number(path: Path, payload: Mapping[str, Any]) -> int | None:
    for key in ("round_number", "round", "number"):
        value = payload.get(key)
        try:
            if value is not None:
                return int(value)
        except (TypeError, ValueError):
            pass
    match = re.search(r"round-(\d+)", path.name)
    return int(match.group(1)) if match else None


def _load_checks(manifest_path: Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Load per-round reconciled checks and attach response cost metadata."""

    run_id = str(manifest.get("run_id", manifest.get("sample_id", "")))
    run_dir = _run_directory(manifest_path, run_id)
    rounds: dict[int, dict[str, Any]] = {}
    if run_dir:
        for check_path in sorted(run_dir.glob("round-*.checks.json")):
            payload = _read_json_document(check_path)
            if not isinstance(payload, Mapping):
                continue
            number = _round_number(check_path, payload)
            if number is None:
                continue
            report = payload.get("reconciled", payload.get("deterministic", payload))
            report_map = _as_mapping(report)
            # ReconciledResult intentionally carries the final status only;
            # copy rule kinds from the deterministic companion so auxiliary
            # error rates can still be classified in the analysis table.
            deterministic = payload.get("deterministic")
            if isinstance(deterministic, Mapping) and isinstance(report_map.get("results"), Sequence):
                kinds = {
                    str(item.get("id")): item.get("kind")
                    for item in deterministic.get("results", ())
                    if isinstance(item, Mapping) and item.get("id") is not None
                }
                if kinds:
                    report_map["results"] = [
                        dict(item, kind=item.get("kind", kinds.get(str(item.get("id")))))
                        if isinstance(item, Mapping) else item
                        for item in report_map["results"]
                    ]
            report_map["round_number"] = number
            response_path = check_path.with_name(check_path.name.replace(".checks.json", ".response.json"))
            if response_path.exists():
                response = _read_json_document(response_path)
                if isinstance(response, Mapping):
                    if "usage" in response:
                        report_map["usage"] = response["usage"]
                    for key in ("elapsed_ms", "response_time_ms", "token_count", "total_tokens"):
                        if key in response:
                            report_map[key] = response[key]
            rounds[number] = report_map
    provided = manifest.get("checks", manifest.get("check_reports", manifest.get("rounds")))
    if isinstance(provided, Mapping):
        provided = provided.get("rounds", provided.get("results", [provided]))
    if isinstance(provided, Sequence) and not isinstance(provided, (str, bytes)):
        for item in provided:
            if isinstance(item, Mapping):
                number = _round_number(Path("round.json"), item)
                if number is not None:
                    rounds[number] = dict(item)
    if not rounds:
        candidate = manifest.get("reconciled", manifest.get("deterministic"))
        if candidate is not None:
            report = _as_mapping(candidate)
            number = _round_number(Path("round.json"), report)
            if number is not None:
                rounds[number] = report
    result = {key: value for key, value in manifest.items() if key in {"token_count", "total_tokens", "tokens", "response_time_ms", "elapsed_ms", "check_time_ms", "rework_count", "rework"}}
    if isinstance(manifest.get("metrics"), Mapping):
        result.update(dict(manifest["metrics"]))
    result["rounds"] = [rounds[key] for key in sorted(rounds)]
    return result


def _compute_metrics(manifest_rows: Sequence[Mapping[str, Any]], ratings: Sequence[Mapping[str, Any]], manifest_path: Path) -> list[Any]:
    from adaptive_constraints.metrics import compute_sample_metrics

    result: list[Any] = []
    for manifest in manifest_rows:
        run_id = str(manifest.get("run_id", manifest.get("sample_id", "")))
        sample_ratings = [
            dict(item)
            for item in ratings
            if str(item.get("sample_id", "")) in {run_id, str(manifest.get("task_id", "")), str(manifest.get("sample_id", ""))}
        ]
        checks = _load_checks(manifest_path, manifest)
        try:
            result.append(compute_sample_metrics(dict(manifest), checks, sample_ratings))
        except (TypeError, ValueError, KeyError):
            # Keep malformed/incomplete fixtures visible as a row rather than
            # aborting the complete report.
            fallback = {
                key: manifest.get(key)
                for key in ("task_id", "model_id", "condition_id", "round_number", "repetition", "category", "difficulty")
                if key in manifest
            }
            fallback.setdefault("task_id", run_id)
            fallback.setdefault("model_id", "")
            fallback.setdefault("condition_id", "")
            result.append(fallback)
    return result


def _rows(metrics: Iterable[Any]) -> list[dict[str, Any]]:
    result = []
    for metric in metrics:
        row = _as_mapping(metric)
        nested = row.pop("rounds", None)
        if isinstance(nested, Sequence) and not isinstance(nested, (str, bytes)):
            # Keep the top-level sample row; round observations are exported
            # separately so no metric is silently replaced by a composite.
            row["rounds"] = list(nested)
        if isinstance(row.get("duplicate_round_numbers"), tuple):
            row["duplicate_round_numbers"] = list(row["duplicate_round_numbers"])
        result.append(row)
    return result


def _round_rows(metrics: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Flatten nested round metrics while retaining sample identity fields."""

    identity = ("task_id", "model_id", "condition_id")
    result: list[dict[str, Any]] = []
    for row in metrics:
        nested = row.get("rounds")
        if not isinstance(nested, Sequence) or isinstance(nested, (str, bytes)):
            continue
        for item in nested:
            round_row = {key: row.get(key) for key in identity}
            round_row["round_number"] = None
            if isinstance(item, Mapping):
                round_row.update(dict(item))
            if round_row.get("round_number") is not None:
                result.append(round_row)
    return result


def _report_mapping(report: Any) -> dict[str, Any]:
    if isinstance(report, pd.DataFrame):
        return {"metrics": report.to_dict(orient="records")}
    data = _as_mapping(report)
    if data:
        return data
    return {"metrics": []}


def _markdown(metrics: list[dict[str, Any]], report: Any, figures: Sequence[Path]) -> str:
    columns = [
        "task_id", "model_id", "condition_id", "hard_rule_adherence_rate",
        "common_total_score", "multi_round_stability", "forbidden_error_rate",
        "fact_overreach_rate", "key_field_missing_rate", "rework_count",
        "token_count", "response_time_ms", "check_time_ms",
    ]
    lines = ["# Experiment outcome analysis", "", "Raw sample metrics are preserved; no composite score is used.", ""]
    lines.append("| " + " | ".join(columns) + " |")
    lines.append("|" + "|".join("---" for _ in columns) + "|")
    for row in metrics:
        values = [row.get(column, "") for column in columns]
        lines.append("| " + " | ".join("" if value is None else str(value) for value in values) + " |")
    report_data = _report_mapping(report)
    comparisons = report_data.get("comparisons", report_data.get("estimates", []))
    if isinstance(comparisons, Sequence) and not isinstance(comparisons, (str, bytes)) and comparisons:
        comparison_columns = ["baseline_id", "model_id", "metric", "n_pairs", "estimate", "ci_low", "ci_high", "effect_size", "adjusted_p_value", "significant"]
        lines.extend(["", "## Paired comparisons", "", "| " + " | ".join(comparison_columns) + " |", "|" + "|".join("---" for _ in comparison_columns) + "|"])
        for item in comparisons:
            row = _as_mapping(item)
            lines.append("| " + " | ".join("" if row.get(column) is None else str(row.get(column)) for column in comparison_columns) + " |")
    lines.extend(["", "## Figures", ""])
    lines.extend(f"- [{path.name}](figures/{path.name})" for path in figures)
    validity = report_data.get("validity", report_data.get("validity_decision"))
    if validity is not None:
        lines.extend(["", "## Validity decision", "", f"`{json.dumps(validity, ensure_ascii=False, default=_json_default)}`"])
    reliability = report_data.get("reliability")
    if isinstance(reliability, Mapping):
        lines.extend(
            [
                "",
                "## Rater reliability",
                "",
                f"Weighted Cohen kappa: `{reliability.get('weighted_kappa', reliability.get('kappa', ''))}`; "
                f"before calibration: `{reliability.get('before')}`; after calibration: `{reliability.get('after')}`.",
            ]
        )
    return "\n".join(lines) + "\n"


def analyze_results(manifest: Path, ratings: Path | None, out: Path, *, structured_id: str = "C4", baseline_ids: Sequence[str] | None = None) -> dict[str, Any]:
    """Run the complete analysis and write Markdown/CSV/JSON/PNG artifacts."""

    manifest = Path(manifest)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest_rows = _manifest_rows(manifest)
    rating_rows = _ratings_rows(ratings)
    metric_objects = _compute_metrics(manifest_rows, rating_rows, manifest)
    metric_rows = _rows(metric_objects)
    frame = pd.DataFrame(metric_rows)
    # Statistics uses protocol vocabulary while SampleMetrics keeps the
    # explicit names used in the raw-data contract.  Preserve the explicit
    # columns and add non-destructive aliases for the comparison layer.
    stats_frame = frame.copy()
    for source, target in (
        ("hard_rule_adherence_rate", "rule_compliance_rate"),
        ("common_total_score", "common_score"),
        ("multi_round_stability", "stability"),
        ("token_count", "tokens"),
        ("response_time_ms", "response_time"),
        ("check_time_ms", "check_time"),
        ("key_field_missing_rate", "missing_key_field_rate"),
    ):
        if source in stats_frame.columns and target not in stats_frame.columns:
            stats_frame[target] = stats_frame[source]

    # Statistical and reliability modules are imported lazily so the loader
    # remains usable for partial fixture datasets.
    statistical_report: Any = frame
    try:
        from adaptive_constraints.statistics import compare_conditions

        conditions = sorted(str(item) for item in stats_frame.get("condition_id", pd.Series(dtype=str)).dropna().unique())
        baselines = list(baseline_ids or [item for item in conditions if item != structured_id])
        if structured_id in conditions and baselines:
            statistical_report = compare_conditions(stats_frame, structured_id, baselines)
    except (ImportError, TypeError, ValueError, KeyError):
        statistical_report = frame

    reliability_report: Any = None
    try:
        from adaptive_constraints.reliability import compute_reliability

        if rating_rows:
            reliability_report = compute_reliability(pd.DataFrame(rating_rows))
    except (ImportError, TypeError, ValueError, KeyError):
        reliability_report = None

    # Keep sample-level rows alongside comparison estimates so round drift,
    # error classes, and costs remain available even when the statistical
    # report only stores paired differences.
    figure_input: Any = {"metrics": metric_rows}
    if statistical_report is not frame:
        figure_input["comparisons"] = _report_mapping(statistical_report).get("comparisons", [])
    figures = render_figures(figure_input, out / "figures")
    round_rows = _round_rows(metric_rows)
    report_data = _report_mapping(statistical_report)
    report_data["metrics"] = metric_rows
    report_data["round_metrics"] = round_rows
    if reliability_report is not None:
        report_data["reliability"] = _report_mapping(reliability_report)
    report_data["figures"] = [str(path.relative_to(out)) for path in figures]
    (out / "analysis.json").write_text(json.dumps(_json_safe(report_data), ensure_ascii=False, indent=2, default=_json_default) + "\n", encoding="utf-8")
    frame.to_csv(out / "metrics.csv", index=False)
    pd.DataFrame(round_rows).to_csv(out / "round_metrics.csv", index=False)
    (out / "report.md").write_text(_markdown(metric_rows, report_data, figures), encoding="utf-8")
    return report_data


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze adaptive-constraint experiment outcomes.")
    parser.add_argument("--manifest", required=True, type=Path, help="manifest.sqlite3, manifest.json, or run directory")
    parser.add_argument("--ratings", type=Path, default=None, help="ratings.sqlite3, CSV, or JSON export")
    parser.add_argument("--out", required=True, type=Path, help="analysis output directory")
    parser.add_argument("--structured-id", default="C4")
    parser.add_argument("--baseline", "--baseline-id", dest="baseline_ids", action="append", default=None)
    args = parser.parse_args(argv)
    analyze_results(args.manifest, args.ratings, args.out, structured_id=args.structured_id, baseline_ids=args.baseline_ids)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
