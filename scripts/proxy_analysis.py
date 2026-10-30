"""Combine AI proxy ratings, compute proxy reliability, and run the analysis.

This is an exploratory proxy analysis.  It is not a human blind rating and must
not be presented as the pre-registered human validity test.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from adaptive_constraints.reliability import compute_reliability

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RATING_DIR = PROJECT_ROOT / "results" / "formal" / "proxy_ratings"
COMBINED = RATING_DIR / "proxy_ratings.json"
RELIABILITY = PROJECT_ROOT / "results" / "formal" / "proxy_reliability.json"
MANIFEST = PROJECT_ROOT / "results" / "formal" / "runs" / "manifest.json"
OUT_DIR = PROJECT_ROOT / "results" / "formal" / "analysis-proxy"
EXPECTED_RUNS = 456


def _load_records() -> list[dict[str, object]]:
    records = []
    for path in sorted(RATING_DIR.glob("proxy_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                if record.get("error"):
                    continue
                records.append(record)
    # Keep the latest record per (sample, rater, phase).
    latest: dict[tuple[str, str, str], dict[str, object]] = {}
    for record in records:
        key = (str(record.get("sample_id")), str(record.get("rater_id")), str(record.get("phase")))
        latest[key] = record
    return list(latest.values())


def main() -> int:
    records = _load_records()
    samples = {str(record.get("sample_id")) for record in records}
    raters = {str(record.get("rater_id")) for record in records}
    phases = {str(record.get("phase")) for record in records}
    print(json.dumps({"records": len(records), "samples": len(samples), "raters": sorted(raters), "phases": sorted(phases)}))
    if len(samples) != EXPECTED_RUNS or len(raters) != 2 or phases != {"initial", "final"}:
        print("rating coverage is incomplete; refusing to run final analysis", file=sys.stderr)
        return 1
    COMBINED.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = compute_reliability(records, weighting="quadratic")
    RELIABILITY.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))

    command = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "analyze_results.py"),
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
    subprocess.run(command, check=True, cwd=PROJECT_ROOT)
    print(f"analysis written to {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
