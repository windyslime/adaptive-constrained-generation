#!/usr/bin/env python3
"""Describe the 4-sample quick check. No p-values: n=1 per condition.

Uses the final rating when one exists and falls back to the initial rating, so a
single-pass check still produces a table. It says which phase each score came
from, because one pass cannot show an initial/final shift.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_constraints.scoring_db import ScoringDatabase  # noqa: E402
from adaptive_constraints.rubric import DIMENSIONS  # noqa: E402


def main() -> None:
    here = Path(__file__).resolve().parents[1]
    database = ScoringDatabase(here / "quick.sqlite3")
    key = json.loads((here / "key_sealed.json").read_text(encoding="utf-8"))
    role = {row["public_id"]: row for row in key["rows"]}

    events = database.events()
    if not events:
        print("还没有评分记录。")
        return

    chosen = {}
    for event in events:
        current = chosen.get(event.sample_id)
        if current is None or (event.phase == "final" and current.phase == "initial"):
            chosen[event.sample_id] = event

    print(f"{'样本':6}{'条件':6}{'类型':9}{'任务':6}{'阶段':8}{'五维':26}{'均分':>6}")
    rows = []
    for sample_id in sorted(chosen):
        event = chosen[sample_id]
        cell = role.get(sample_id, {})
        values = [event.scores[dim] for dim in DIMENSIONS]
        rows.append((event.common_score, cell.get("condition", "?"), sample_id))
        print(
            f"{sample_id:6}{cell.get('condition', '?'):6}{cell.get('category', '?'):9}"
            f"{cell.get('task_id', '?'):6}{event.phase:8}{str(values):26}{event.common_score:>6.1f}"
        )

    print("\n按共同总分排序：")
    for score, condition, sample_id in sorted(rows, reverse=True):
        print(f"  {condition:4} {score:.1f}  ({sample_id})")

    print("\n各维度在这几个样本上的取值：")
    for dimension in DIMENSIONS:
        column = [chosen[sample_id].scores[dimension] for sample_id in sorted(chosen)]
        note = "（无区分度）" if max(column) == min(column) else ""
        print(f"  {dimension}: {column}  均值 {sum(column) / len(column):.2f}{note}")

    print("\n读这些数字时注意：")
    print("· 每条件 1 个样本、1 名评分者：算不了 κ，做不了显著性检验")
    print("· 排序差异可能来自样本本身（任务、轮次、难度），不是条件的因果效应")
    print("· 某个维度全样本同分时，它不提供排序信息，只是把所有均分一起抬高或压低")
    if len({event.phase for event in chosen.values()}) == 1:
        print("· 只有一轮评分，没有初评/复评差异可看")


if __name__ == "__main__":
    main()
