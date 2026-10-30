"""Import the two GPT observer proxy-rating exports and run proxy analysis.

The four observer files use blinded sample IDs (O2-....).  This script maps them
to run_ids with observer_2_key.json, adds missing initial phases, validates
coverage/scores, computes proxy inter-rater agreement, and invokes the existing
analysis pipeline.  All output is explicitly proxy/exploratory, not human.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from adaptive_constraints.rubric import DIMENSIONS, common_total_score
from adaptive_constraints.reliability import compute_reliability

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "results" / "formal"
KEY_PATH = FORMAL / "observer_2_key.json"
MANIFEST = FORMAL / "runs" / "manifest.json"
COMBINED = FORMAL / "gpt_proxy_ratings.json"
RELIABILITY = FORMAL / "gpt_proxy_reliability.json"
OUT_DIR = FORMAL / "analysis-gpt-proxy"

FILES = [
    (FORMAL / "observer_1_initial.jsonl", "observer_1", "initial"),
    (FORMAL / "observer_1_final.jsonl", "observer_1", "final"),
    (FORMAL / "observer_2_initial.jsonl", "observer_2", "initial"),
    (FORMAL / "observer_2_final.jsonl", "observer_2", "final"),
]


def _manifest_run_ids() -> set[str]:
    records = [json.loads(line) for line in MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    latest: dict[str, dict[str, object]] = {}
    for record in records:
        latest[str(record["run_id"])] = record
    return {run_id for run_id, record in latest.items() if record.get("status") == "completed"}


def main() -> int:
    key = json.loads(KEY_PATH.read_text(encoding="utf-8"))
    mapping = {str(item["sample_id"]): str(item["run_id"]) for item in key["samples"]}
    expected_runs = _manifest_run_ids()
    records: list[dict[str, object]] = []
    seen: set[tuple[str, str, str]] = set()
    issues: list[str] = []
    for path, rater, default_phase in FILES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            blind_id = str(row["sample_id"])
            run_id = mapping.get(blind_id)
            if run_id is None:
                issues.append(f"{path.name}: unknown blinded sample {blind_id}")
                continue
            if run_id not in expected_runs:
                issues.append(f"{path.name}: run {run_id} is not a completed matrix run")
            scores = row.get("scores")
            if not isinstance(scores, dict) or set(scores) != set(DIMENSIONS):
                issues.append(f"{path.name}: {blind_id} has invalid dimensions")
                continue
            if any(isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4 for value in scores.values()):
                issues.append(f"{path.name}: {blind_id} has invalid score range")
                continue
            phase = str(row.get("phase") or default_phase)
            key_tuple = (run_id, rater, phase)
            if key_tuple in seen:
                issues.append(f"duplicate record: {key_tuple}")
                continue
            seen.add(key_tuple)
            common = row.get("common_score")
            computed = common_total_score(scores)
            if common is None:
                common = computed
            records.append(
                {
                    "sample_id": run_id,
                    "blind_sample_id": blind_id,
                    "run_id": run_id,
                    "rater_id": rater,
                    "phase": phase,
                    "scores": scores,
                    "common_score": common,
                    "notes": row.get("notes", ""),
                    "rating_origin": row.get("rating_origin", ""),
                    "blind_integrity": row.get("blind_integrity"),
                    "category": row.get("category"),
                    "created_at": row.get("created_at"),
                }
            )
    if issues:
        print(json.dumps({"issues": issues[:50], "count": len(issues)}, ensure_ascii=False, indent=2))
        return 1
    samples = {str(record["sample_id"]) for record in records}
    if samples != expected_runs or len(records) != len(expected_runs) * 4:
        print(
            json.dumps(
                {
                    "coverage_error": True,
                    "expected_runs": len(expected_runs),
                    "samples_with_ratings": len(samples),
                    "expected_records": len(expected_runs) * 4,
                    "records": len(records),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    COMBINED.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    reliability = compute_reliability(records, weighting="quadratic")
    RELIABILITY.write_text(json.dumps(reliability.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": "ok", "runs": len(expected_runs), "records": len(records), "reliability": reliability.to_dict()}, ensure_ascii=False, indent=2))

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
    print(f"written: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
