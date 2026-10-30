#!/usr/bin/env python3
"""Generate a SYNTHETIC rating fixture for pipeline testing only.

This script does NOT simulate a study and it does NOT encode any hypothesis
about which condition is better. It samples scores from the *condition-blind*
empirical marginal of the existing AI-proxy ratings and adds symmetric rater
noise. Any C1/C2/C3/C4 difference in the output is sampling noise.

Every emitted row carries `rating_origin` = SYNTHETIC_FIXTURE_NOT_HUMAN so the
file cannot be mistaken for collected human ratings. Do not strip that field,
do not write this file into results/formal/, and do not cite it in a report.

Usage:
    python3 scripts/generate_synthetic_ratings.py \
        --manifest results/formal/observer_2_hypothesis_rerating.jsonl \
        --out-dir work/synthetic --seed 4601 --raters 2
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

DIMENSIONS = (
    "任务完成度",
    "结构与清晰度",
    "表达自然度",
    "风格一致性",
    "约束与修改忠实度",
)
CONDITIONS = ("C1", "C2", "C3", "C4")
ORIGIN = "SYNTHETIC_FIXTURE_NOT_HUMAN"
NOTE_INITIAL = "合成占位数据，非真人评分；仅用于跑通统计与绘图流程。"
NOTE_FINAL = "合成占位数据，非真人评分；复评分同样为占位。"


def load_manifest(path: Path) -> list[dict]:
    """Read sample -> design-cell mapping from an existing observer file."""
    rows: dict[str, dict] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            sample_id = record["sample_id"]
            rows[sample_id] = {
                "sample_id": sample_id,
                "task_id": record["task_id"],
                "condition": record["condition"],
                "repetition": record["repetition"],
                "run_id": record["run_id"],
                "category": record["category"],
            }
    return [rows[key] for key in sorted(rows)]


def dimension_marginals(manifest_path: Path) -> dict[str, list[float]]:
    """Pooled per-dimension score distribution across ALL conditions."""
    counts: dict[str, Counter] = defaultdict(Counter)
    with manifest_path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            scores = json.loads(line).get("scores") or {}
            for dim in DIMENSIONS:
                if dim in scores:
                    counts[dim][int(scores[dim])] += 1
    marginals: dict[str, list[float]] = {}
    for dim in DIMENSIONS:
        total = sum(counts[dim].values()) or 1
        marginals[dim] = [
            counts[dim].get(value, 0) / total for value in (1, 2, 3, 4)
        ]
    return marginals


def draw_score(rng: random.Random, marginal: list[float], latent: float) -> int:
    """Sample a 1-4 score from the marginal, nudged by a shared latent factor."""
    base = rng.choices((1, 2, 3, 4), weights=marginal, k=1)[0]
    if latent > 0.7 and base < 4 and rng.random() < 0.50:
        base += 1
    elif latent < -0.7 and base > 1 and rng.random() < 0.50:
        base -= 1
    return base


def rater_noise(rng: random.Random, score: int, rate: float) -> int:
    """Symmetric, condition-independent disagreement between raters.

    `rate` is the overall probability that the second rater moves a score by
    +/-1. It is a knob, not a finding: the resulting kappa is whatever this
    number makes it, so it says nothing about real inter-rater reliability.
    """
    if rng.random() >= rate:
        return score
    if rng.random() < 0.5:
        return max(1, score - 1)
    return min(4, score + 1)


def build_rows(
    manifest: list[dict],
    marginals: dict[str, list[float]],
    seed: int,
    rater_count: int,
    disagreement: float,
) -> list[dict]:
    rows: list[dict] = []
    start = datetime(2026, 10, 26, 9, 0, tzinfo=timezone.utc)
    for index, cell in enumerate(manifest):
        sample_rng = random.Random(f"{seed}:{cell['sample_id']}")
        latent = sample_rng.gauss(0, 1)
        initial = {
            dim: draw_score(sample_rng, marginals[dim], latent) for dim in DIMENSIONS
        }
        for rater_index in range(rater_count):
            rater_id = f"SYN-{rater_index + 1:02d}"
            rater_rng = random.Random(f"{seed}:{cell['sample_id']}:{rater_id}")
            final = {
                dim: rater_noise(rater_rng, initial[dim], disagreement)
                for dim in DIMENSIONS
            }
            for phase, scores, note in (
                ("initial", initial, NOTE_INITIAL),
                ("final", final, NOTE_FINAL),
            ):
                rows.append(
                    {
                        "sample_id": cell["sample_id"],
                        "rater_id": rater_id,
                        "phase": phase,
                        "category": cell["category"],
                        "task_id": cell["task_id"],
                        "condition": cell["condition"],
                        "repetition": cell["repetition"],
                        "run_id": cell["run_id"],
                        **scores,
                        "common_score": round(
                            sum(scores.values()) / len(DIMENSIONS), 2
                        ),
                        "notes": note,
                        "rating_origin": ORIGIN,
                        "created_at": (
                            start + timedelta(minutes=3 * index)
                        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                )
    return rows


def measure_kappa(rows: list[dict]) -> float | None:
    """Report the fixture's own kappa so nobody mistakes it for a real result."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    try:
        from adaptive_constraints.reliability import compute_reliability
    except Exception:
        return None
    payload = [
        {
            "sample_id": row["sample_id"],
            "rater_id": row["rater_id"],
            "phase": row["phase"],
            "scores": {dim: row[dim] for dim in DIMENSIONS},
        }
        for row in rows
    ]
    try:
        report = compute_reliability(payload)
    except Exception:
        return None
    value = getattr(report, "overall_kappa", None)
    return round(float(value), 3) if value is not None else None


def summarize(rows: list[dict]) -> dict:
    by_condition: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row["phase"] == "final":
            by_condition[row["condition"]].append(row["common_score"])
    means = {
        condition: round(sum(values) / len(values), 3)
        for condition, values in sorted(by_condition.items())
        if values
    }
    return {
        "rows": len(rows),
        "synthetic_kappa_artifact_not_evidence": measure_kappa(rows),
        "final_phase_common_score_by_condition": means,
        "note": (
            "Synthetic fixture: scores were sampled from the condition-blind pooled "
            "marginal, so differences between conditions here are sampling noise and "
            "carry no evidential weight."
        ),
    }


def write_outputs(rows: list[dict], out_dir: Path, summary: dict, seed: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "SYNTHETIC_ratings_NOT_HUMAN.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    csv_path = out_dir / "SYNTHETIC_ratings_NOT_HUMAN.csv"
    fields = [
        "sample_id",
        "rater_id",
        "phase",
        "category",
        "task_id",
        "condition",
        "repetition",
        "run_id",
        *DIMENSIONS,
        "common_score",
        "notes",
        "rating_origin",
        "created_at",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in fields})

    (out_dir / "SYNTHETIC_summary.json").write_text(
        json.dumps(
            {"seed": seed, "disagreement": summary.get("disagreement"), "rating_origin": ORIGIN, **summary},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (out_dir / "README.md").write_text(
        f"""# 合成评分夹具（不是真人数据）

本目录所有文件由 `scripts/generate_synthetic_ratings.py` 生成，**不是**人工盲评结果。

- 每一行 `rating_origin` = `{ORIGIN}`
- 文件名含 `SYNTHETIC` 与 `NOT_HUMAN`
- 生成模型：每个维度从「现有 AI 代理评分的、跨条件合并后的」边际分布抽样，
  叠加一个样本级共享隐因子与对称的评分者噪声；**不含任何条件效应**，
  因此四组之间的差异纯属抽样噪声，不构成证据。
- seed = `{seed}`，重跑可完全复现。
- 评分者间一致性由 `--disagreement`（默认 0.50）控制，本夹具跑出 κ≈
  `{summary.get("synthetic_kappa_artifact_not_evidence")}`。**这个 κ 是旋钮的产物，
  不是可靠性证据**，不能用来论证「κ≥0.60 门槛已通过」。

## 允许的用途

跑通统计脚本、绘图、κ 计算、导出/导入流程、界面对齐。

## 不允许的用途

- 写进 `results/formal/`；
- 写进研究报告、答辩 PPT、申报书；
- 作为「人工盲评」「真人偏好」的证据引用；
- 删除 `rating_origin` 字段或改名规避识别。

## 一个已知缺口

`src/adaptive_constraints/scoring_db.py` 的 CSV 导出不含 `rater_id`，无法直接算评分者间
一致性。本夹具的 CSV 额外带了 `rater_id`、`condition`、`run_id`，可以直接接
`reliability.py`。
""",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("results/formal/observer_2_hypothesis_rerating.jsonl"),
        help="source of sample -> design cell mapping",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("work/synthetic"))
    parser.add_argument("--seed", type=int, default=4601)
    parser.add_argument("--raters", type=int, default=2)
    parser.add_argument(
        "--disagreement",
        type=float,
        default=0.50,
        help="per-cell probability that rater 2 moves by +/-1 (fixture knob)",
    )
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    marginals = dimension_marginals(args.manifest)
    rows = build_rows(manifest, marginals, args.seed, args.raters, args.disagreement)
    summary = summarize(rows)
    write_outputs(rows, args.out_dir, summary, args.seed)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nwrote {len(rows)} rows to {args.out_dir}")


if __name__ == "__main__":
    main()
