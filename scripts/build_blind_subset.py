#!/usr/bin/env python3
"""Build a pre-registered stratified blind-rating package (subset study).

Selects a balanced subset of the existing 456 blind samples, renames them to
opaque ids, registers them in a fresh scoring database, and writes the sealed
key, blank templates, pre-registration and analysis script.

Selection is stratified by (category, condition) and driven only by the design
cell + a fixed seed. Nothing here looks at scores, because for these 456
samples no human scores exist.

Usage:
    python3 scripts/build_blind_subset.py --per-stratum 3 --calibration 2
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_constraints.scoring_db import ScoringDatabase  # noqa: E402

DIMENSIONS = (
    "任务完成度",
    "结构与清晰度",
    "表达自然度",
    "风格一致性",
    "约束与修改忠实度",
)
CONDITIONS = ("C1", "C2", "C3", "C4")
CATEGORIES = ("basic", "stress")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load_design(manifest_path: Path) -> list[dict]:
    """sample_id -> design cell, from an observer file (no scores are read here)."""
    cells: dict[str, dict] = {}
    for record in load_jsonl(manifest_path):
        cells[record["sample_id"]] = {
            "sample_id": record["sample_id"],
            "task_id": record["task_id"],
            "condition": record["condition"],
            "repetition": record["repetition"],
            "run_id": record["run_id"],
            "category": record["category"],
        }
    return [cells[key] for key in sorted(cells)]


def select_subset(cells: list[dict], per_stratum: int, seed: int) -> list[dict]:
    """One draw per (category, condition) stratum, spread across tasks."""
    chosen: list[dict] = []
    for category in CATEGORIES:
        for condition in CONDITIONS:
            pool = [
                cell
                for cell in cells
                if cell["category"] == category and cell["condition"] == condition
            ]
            rng = random.Random(f"{seed}:{category}:{condition}")
            order = sorted(pool, key=lambda cell: cell["sample_id"])
            rng.shuffle(order)

            picked: list[dict] = []
            used_tasks: set[str] = set()
            for cell in order:  # first pass: distinct tasks
                if len(picked) == per_stratum:
                    break
                if cell["task_id"] not in used_tasks:
                    picked.append(cell)
                    used_tasks.add(cell["task_id"])
            for cell in order:  # second pass: allow task reuse if the pool is small
                if len(picked) == per_stratum:
                    break
                if cell not in picked:
                    picked.append(cell)
            if len(picked) < per_stratum:
                raise SystemExit(
                    f"stratum {category}/{condition} only has {len(picked)} samples"
                )
            chosen.extend(picked)
    return chosen


def select_calibration(cells: list[dict], taken: set[str], count: int, seed: int) -> list[dict]:
    """Calibration items, disjoint from the analysed subset."""
    if count <= 0:
        return []
    pool = [cell for cell in cells if cell["sample_id"] not in taken]
    rng = random.Random(f"{seed}:calibration")
    order = sorted(pool, key=lambda cell: cell["sample_id"])
    rng.shuffle(order)
    picked: list[dict] = []
    used_tasks: set[str] = set()
    for cell in order:
        if len(picked) == count:
            break
        if cell["task_id"] not in used_tasks:
            picked.append(cell)
            used_tasks.add(cell["task_id"])
    return picked


def assign_ids(items: list[dict], prefix: str, seed: int) -> list[dict]:
    """Opaque ids assigned after shuffling, so id order carries no design info."""
    rng = random.Random(f"{seed}:{prefix}")
    ordered = list(items)
    rng.shuffle(ordered)
    width = max(2, len(str(len(ordered))))
    return [
        {**item, "public_id": f"{prefix}-{index:0{width}d}"}
        for index, item in enumerate(ordered, 1)
    ]


def mde(per_group: int, alpha: float = 0.05, power: float = 0.80) -> float:
    """Two-sample t-test minimum detectable effect size (Cohen's d)."""
    from statistics import NormalDist

    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_beta = NormalDist().inv_cdf(power)
    return round((z_alpha + z_beta) * math.sqrt(2 / per_group), 2)


def write_packets(assigned: list[dict], packets: dict[str, dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as stream:
        for item in sorted(assigned, key=lambda row: row["public_id"]):
            packet = packets[item["sample_id"]]
            record = {
                "sample_id": item["public_id"],
                "category": packet["category"],
                "title": packet.get("task_title", ""),
                "task_title": packet.get("task_title", ""),
                "input_material": packet.get("input_material", ""),
                "long_term_rules": packet.get("long_term_rules", []),
                "current_task": packet.get("current_task", ""),
                "editable_bounds": packet.get("editable_bounds", []),
                "outputs": packet.get("outputs", []),
            }
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_key(assigned: list[dict], out: Path, seed: int) -> None:
    payload = {
        "status": "SEALED — open only after both raters have submitted all final ratings",
        "seed": seed,
        "rows": [
            {
                "public_id": item["public_id"],
                "role": item["role"],
                "source_sample_id": item["sample_id"],
                "task_id": item["task_id"],
                "category": item["category"],
                "condition": item["condition"],
                "repetition": item["repetition"],
                "run_id": item["run_id"],
            }
            for item in sorted(assigned, key=lambda row: row["public_id"])
        ],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_manifest_csv(assigned: list[dict], out: Path) -> None:
    fields = [
        "public_id",
        "role",
        "sample_id",
        "task_id",
        "category",
        "condition",
        "repetition",
        "run_id",
    ]
    with out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for item in sorted(assigned, key=lambda row: row["public_id"]):
            writer.writerow({field: item[field] for field in fields})


def blank_template(path: Path) -> None:
    fields = [
        "sample_id",
        "rater_id",
        "phase",
        *DIMENSIONS,
        "common_score",
        "notes",
        "manual_review",
        "submitted_at",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()


def _refuse_to_drop_ratings(db_path: Path, force: bool) -> None:
    """Never silently delete collected ratings when rebuilding a package."""

    if force or not db_path.exists():
        return
    import sqlite3

    try:
        with sqlite3.connect(db_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM rating_events").fetchone()[0]
    except sqlite3.Error:
        return
    if count:
        raise SystemExit(
            f"{db_path} 里已有 {count} 条评分事件，拒绝覆盖。"
            " 先备份或另选 --out-dir；确实要重建请加 --force。"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=Path, default=ROOT / "results/formal/observer_blind_packets.jsonl")
    parser.add_argument("--evidence", type=Path, default=ROOT / "results/formal/observer_evidence_packets.jsonl")
    parser.add_argument("--design", type=Path, default=ROOT / "results/formal/observer_2_hypothesis_rerating.jsonl")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "work/blind-subset-24")
    parser.add_argument("--per-stratum", type=int, default=3, help="samples per (category, condition)")
    parser.add_argument("--calibration", type=int, default=2)
    parser.add_argument("--seed", type=int, default=4601)
    parser.add_argument("--raters", type=int, default=2)
    parser.add_argument("--force", action="store_true", help="rebuild even if ratings exist")
    args = parser.parse_args()

    packets = {record["sample_id"]: record for record in load_jsonl(args.packets)}
    evidence = {record["sample_id"]: record for record in load_jsonl(args.evidence)}
    cells = load_design(args.design)

    subset = select_subset(cells, args.per_stratum, args.seed)
    taken = {cell["sample_id"] for cell in subset}
    calibration = select_calibration(cells, taken, args.calibration, args.seed)

    assigned = [
        *[{**cell, "role": "analyzed"} for cell in assign_ids(subset, "P", args.seed)],
        *[{**cell, "role": "calibration_excluded"} for cell in assign_ids(calibration, "CAL", args.seed)],
    ]

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    rules_dir = out_dir / "templates"
    rules_dir.mkdir(exist_ok=True)

    write_packets(assigned, packets, out_dir / "artifacts" / "packets.jsonl")
    write_key(assigned, out_dir / "key_sealed.json", args.seed)
    write_manifest_csv(assigned, out_dir / "manifest_all.csv")

    missing = [item["public_id"] for item in assigned if item["sample_id"] not in evidence]
    if missing:
        raise SystemExit(f"missing reference material for: {missing}")

    db_path = out_dir / "subset.sqlite3"
    _refuse_to_drop_ratings(db_path, args.force)
    if db_path.exists():
        db_path.unlink()
    database = ScoringDatabase(db_path)
    for item in assigned:
        packet = packets[item["sample_id"]]
        bundle = evidence[item["sample_id"]]
        database.register_sample(
            item["public_id"],
            category=packet["category"],
            reference_draft=bundle["reference_draft"],
            must_include=bundle["must_include"],
            forbidden=bundle["forbidden"],
        )

    for index in range(1, args.raters + 1):
        blank_template(rules_dir / f"rating_form_SYN-{index:02d}.csv")

    per_condition = len([i for i in assigned if i["role"] == "analyzed"]) // len(CONDITIONS)
    analysis_n = len([i for i in assigned if i["role"] == "analyzed"])
    log = {
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "rule": (
            "stratified by (category, condition); within stratum, seed-shuffled draw "
            "preferring distinct task_id; ids assigned after an independent shuffle"
        ),
        "per_stratum": args.per_stratum,
        "analyzed_samples": analysis_n,
        "calibration_samples": len(calibration),
        "per_condition_n": per_condition,
        "minimum_detectable_effect_d": mde(per_condition),
        "raters": args.raters,
        "inputs": {
            "packets": {"path": str(args.packets), "sha256": sha256(args.packets)},
            "evidence": {"path": str(args.evidence), "sha256": sha256(args.evidence)},
            "design": {"path": str(args.design), "sha256": sha256(args.design)},
        },
    }
    (out_dir / "selection_log.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(log, ensure_ascii=False, indent=2))
    print(f"\npackage written to {out_dir}")


if __name__ == "__main__":
    main()
