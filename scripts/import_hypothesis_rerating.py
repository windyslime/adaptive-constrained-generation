"""Re-analyze the condition-exposed hypothesis re-rating as a new proxy version."""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from scipy.stats import t as tdist
from scipy.stats import wilcoxon

from adaptive_constraints.rubric import DIMENSIONS, common_total_score
from adaptive_constraints.reliability import compute_reliability
from adaptive_constraints.statistics import holm_correction

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "results" / "formal"
KEY_PATH = FORMAL / "observer_2_key.json"
MANIFEST = FORMAL / "runs" / "manifest.json"
COMBINED = FORMAL / "hypothesis_rerating_combined.json"
RELIABILITY = FORMAL / "hypothesis_rerating_reliability.json"
PREFERENCE = FORMAL / "hypothesis_rerating_preference.json"
OUT_DIR = FORMAL / "analysis-hypothesis-rerating"

FILES = [
    (FORMAL / "observer_1_hypothesis_rerating.jsonl", "observer_1", "rerated_scores", "exploratory_overall_human_preference_prediction"),
    (FORMAL / "observer_2_hypothesis_rerating.jsonl", "observer_2", "scores", "exploratory_human_preference_prediction"),
]


def _manifest_runs() -> dict[str, dict[str, object]]:
    records = [json.loads(line) for line in MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    latest: dict[str, dict[str, object]] = {}
    for record in records:
        latest[str(record["run_id"])] = record
    return {run_id: record for run_id, record in latest.items() if record.get("status") == "completed"}


def _preference(value: object) -> float | None:
    if isinstance(value, dict):
        value = value.get("score")
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 4 else None


def _paired_preference(records: list[dict[str, object]], field: str) -> dict[str, object]:
    means: dict[tuple[str, str], list[float]] = defaultdict(list)
    for record in records:
        value = _preference(record.get(field))
        if value is None:
            continue
        means[(str(record["task_id"]), str(record["condition"]))].append(value)
    task_means = {key: sum(values) / len(values) for key, values in means.items()}
    tasks = sorted({task for task, _ in task_means})
    result: dict[str, object] = {}
    raw_p = []
    for baseline in ("C1", "C2", "C3"):
        diffs = []
        wins = ties = 0
        for task in tasks:
            c4 = task_means.get((task, "C4"))
            base = task_means.get((task, baseline))
            if c4 is None or base is None:
                continue
            diff = c4 - base
            diffs.append(diff)
            if diff > 0:
                wins += 1
            elif diff == 0:
                ties += 1
        if not diffs:
            continue
        mean = statistics.mean(diffs)
        se = statistics.stdev(diffs) / (len(diffs) ** 0.5)
        critical = tdist.ppf(0.975, len(diffs) - 1)
        p_value = 0.0 if all(value == 0 for value in diffs) else float(wilcoxon(diffs, zero_method="wilcox", alternative="two-sided").pvalue)
        raw_p.append(p_value)
        result[baseline] = {
            "n_tasks": len(diffs),
            "mean_difference_c4_minus_baseline": round(mean, 6),
            "ci95": [round(mean - critical * se, 6), round(mean + critical * se, 6)],
            "wins": wins,
            "ties": ties,
            "p_value": round(p_value, 6),
            "task_differences": dict(zip(tasks, [round(value, 6) for value in diffs])),
        }
    adjusted = holm_correction(raw_p)
    for baseline, value in zip(("C1", "C2", "C3"), adjusted):
        if baseline in result:
            result[baseline]["holm_adjusted_p"] = round(float(value), 6)
            result[baseline]["significant_holm"] = bool(value < 0.05)
    return result


def main() -> int:
    key = json.loads(KEY_PATH.read_text(encoding="utf-8"))
    mapping = {str(item["sample_id"]): str(item["run_id"]) for item in key["samples"]}
    manifest = _manifest_runs()
    expected = set(manifest)
    records: list[dict[str, object]] = []
    preference_by_rater: dict[str, list[dict[str, object]]] = {}
    issues: list[str] = []
    for path, rater, score_field, preference_field in FILES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            blind_id = str(row.get("sample_id"))
            run_id = str(row.get("run_id") or mapping.get(blind_id) or "")
            if not run_id or run_id not in expected:
                issues.append(f"{path.name}: unknown run for {blind_id}")
                continue
            scores = row.get(score_field)
            if not isinstance(scores, dict) or set(scores) != set(DIMENSIONS):
                issues.append(f"{path.name}: invalid score dimensions for {blind_id}")
                continue
            if any(isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 4 for v in scores.values()):
                issues.append(f"{path.name}: invalid score range for {blind_id}")
                continue
            common = row.get("common_score", common_total_score(scores))
            record = {
                "sample_id": run_id,
                "blind_sample_id": blind_id,
                "run_id": run_id,
                "rater_id": rater,
                "phase": "final",
                "source_phase": "hypothesis_rerating",
                "task_id": row.get("task_id") or manifest[run_id].get("task_id"),
                "condition": row.get("condition"),
                "category": row.get("category"),
                "scores": scores,
                "common_score": common,
                "preference_prediction": _preference(row.get(preference_field)),
                "rating_origin": row.get("rating_origin"),
                "blind_integrity": row.get("blind_integrity"),
                "hypothesis_exposed": row.get("hypothesis_exposed"),
                "condition_exposed": row.get("condition_exposed"),
                "notes": row.get("notes") or row.get("preference_rationale") or row.get("five_dimension_rationale", ""),
                "created_at": row.get("created_at"),
            }
            records.append(record)
            preference_by_rater.setdefault(rater, []).append(record)
    if issues:
        print(json.dumps({"issues": issues[:50], "count": len(issues)}, ensure_ascii=False, indent=2))
        return 1
    samples = {str(record["sample_id"]) for record in records}
    if samples != expected or len(records) != len(expected) * 2:
        print(json.dumps({"coverage_error": True, "expected_runs": len(expected), "samples": len(samples), "records": len(records)}, ensure_ascii=False))
        return 1
    COMBINED.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    reliability = compute_reliability(records, weighting="quadratic")
    RELIABILITY.write_text(json.dumps(reliability.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    preference = {
        rater: _paired_preference(rows, "preference_prediction")
        for rater, rows in preference_by_rater.items()
    }
    PREFERENCE.write_text(json.dumps(preference, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": "ok", "runs": len(expected), "records": len(records), "reliability": reliability.to_dict(), "preference": preference}, ensure_ascii=False, indent=2))

    command = [
        sys.executable,
        str(ROOT / "scripts" / "analyze_results.py"),
        "--manifest",
        str(MANIFEST),
        "--ratings",
        str(COMBINED),
        "--out",
        str(OUT_DIR),
        "--structured-id",
        "C4",
        "--baseline",
        "C1",
        "--baseline",
        "C2",
        "--baseline",
        "C3",
    ]
    subprocess.run(command, check=True, cwd=ROOT)
    print(f"written: {COMBINED}")
    print(f"written: {RELIABILITY}")
    print(f"written: {PREFERENCE}")
    print(f"written: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
