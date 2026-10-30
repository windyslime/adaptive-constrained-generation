#!/usr/bin/env python3
"""Analyse the pre-registered blind subset (24 samples) after unsealing.

Reads rating events from the subset database, joins them to the sealed key,
drops calibration items, and writes a report that states its own limits.

The subset is small on purpose: n=6 per condition. This script therefore leads
with descriptive statistics and confidence intervals, treats the C4-vs-C1 test
as the single pre-registered primary comparison, and labels everything else
exploratory. It never prints a bare "C4 wins".

Usage:
    python3 analysis/summarize_subset.py \
        --db subset.sqlite3 --key key_sealed.json --out analysis/REPORT.md
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

def _project_root() -> Path:
    """Walk up until the package being imported is visible."""
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "src" / "adaptive_constraints").is_dir():
            return candidate
    raise SystemExit("cannot locate src/adaptive_constraints; run from the project checkout")


ROOT = _project_root()
sys.path.insert(0, str(ROOT / "src"))

from adaptive_constraints.reliability import compute_reliability  # noqa: E402

DIMENSIONS = (
    "任务完成度",
    "结构与清晰度",
    "表达自然度",
    "风格一致性",
    "约束与修改忠实度",
)
CONDITIONS = ("C1", "C2", "C3", "C4")


def load_events(db_path: Path) -> list[dict]:
    sys.path.insert(0, str(ROOT / "src"))
    from adaptive_constraints.scoring_db import ScoringDatabase

    database = ScoringDatabase(db_path)
    return [
        {
            "sample_id": event.sample_id,
            "rater_id": event.rater_id,
            "phase": event.phase,
            "scores": event.scores,
            "common_score": event.common_score,
            "notes": event.notes,
            "category": event.category,
        }
        for event in database.events()
    ]


def per_condition(values: dict[str, list[float]]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for condition, scores in sorted(values.items()):
        if not scores:
            continue
        out[condition] = {
            "n": len(scores),
            "mean": round(mean(scores), 3),
            "sd": round(stdev(scores), 3) if len(scores) > 1 else 0.0,
        }
    return out


def bootstrap_diff(a: list[float], b: list[float], seed: int = 4601, draws: int = 20000) -> tuple[float, float, float]:
    """Mean(a) - Mean(b) with a percentile bootstrap CI."""
    rng = random.Random(seed)
    point = mean(a) - mean(b)
    samples = sorted(
        mean(rng.choices(a, k=len(a))) - mean(rng.choices(b, k=len(b)))
        for _ in range(draws)
    )
    low = samples[int(0.025 * draws)]
    high = samples[int(0.975 * draws) - 1]
    return round(point, 3), round(low, 3), round(high, 3)


def permutation_p(a: list[float], b: list[float], seed: int = 4601, draws: int = 20000) -> float:
    rng = random.Random(seed)
    observed = abs(mean(a) - mean(b))
    pooled = list(a) + list(b)
    hits = 0
    for _ in range(draws):
        rng.shuffle(pooled)
        if abs(mean(pooled[: len(a)]) - mean(pooled[len(a) :])) >= observed:
            hits += 1
    return round((hits + 1) / (draws + 1), 4)


def holm(pairs: dict[str, float]) -> dict[str, float]:
    ordered = sorted(pairs.items(), key=lambda item: item[1])
    total = len(ordered)
    adjusted: dict[str, float] = {}
    running = 0.0
    for index, (name, value) in enumerate(ordered):
        threshold = (total - index) * value
        running = max(running, threshold)
        adjusted[name] = round(min(1.0, running), 4)
    return adjusted


def build_report(events: list[dict], key: dict, subset_meta: dict) -> str:
    role = {row["public_id"]: row for row in key["rows"]}
    analyzed = {pid for pid, row in role.items() if row["role"] == "analyzed"}
    dropped = sorted({event["sample_id"] for event in events} - analyzed)

    # The sample is the unit of analysis: two raters on one sample are averaged,
    # not treated as two independent observations.
    per_sample: dict[str, list[float]] = defaultdict(list)
    ratings = 0
    for event in events:
        pid = event["sample_id"]
        if pid not in analyzed or event["phase"] != "final":
            continue
        per_sample[pid].append(event["common_score"])
        ratings += 1

    final: dict[str, list[float]] = defaultdict(list)
    by_category: dict[tuple[str, str], list[float]] = defaultdict(list)
    for pid, values in per_sample.items():
        condition = role[pid]["condition"]
        category = role[pid]["category"]
        sample_score = mean(values)
        final[condition].append(sample_score)
        by_category[(category, condition)].append(sample_score)

    reliability = None
    try:
        reliability = compute_reliability(events)
    except Exception as error:  # pragma: no cover - diagnostics only
        reliability = f"κ 计算失败：{error}"

    overall = per_condition(final)
    lines: list[str] = []
    lines.append("# 子集盲评报告（预注册 n=24）\n")
    lines.append("> 本报告只覆盖预注册的 24 个盲评样本（每个条件 6 个，basic/stress 各 3 个）。")
    lines.append(f"> 每个条件的 n={subset_meta.get('per_condition_n')}，最小可检测效应 d≈"
                 f"{subset_meta.get('minimum_detectable_effect_d')}，属于**先导性**证据。")
    lines.append("> 不得把本报告的结果写成「全部 456 个样本」或「所有任务」的结论。\n")

    if dropped:
        lines.append(f"已排除的非分析样本：{', '.join(dropped)}（校准用，按协议不进入统计）。\n")

    lines.append("## 1. 共同总分（复评，按条件）\n")
    lines.append(f"单位是**样本**：同一被评样本的两名评分者取平均，共 {len(per_sample)} 个样本、"
                 f"{ratings} 条评分。不把同一输出的两条评分当作两个独立观测。\n")
    lines.append("| 条件 | 样本数 | 均值 | 标准差 |")
    lines.append("|---|---:|---:|---:|")
    for condition in CONDITIONS:
        row = overall.get(condition)
        if row:
            lines.append(f"| {condition} | {row['n']} | {row['mean']:.3f} | {row['sd']:.3f} |")
    lines.append("")

    lines.append("## 2. 分任务类型\n")
    lines.append("| 类型 | 条件 | n | 均值 |")
    lines.append("|---|---|---:|---:|")
    for category in ("basic", "stress"):
        for condition in CONDITIONS:
            values = by_category.get((category, condition), [])
            if values:
                lines.append(f"| {category} | {condition} | {len(values)} | {mean(values):.3f} |")
    lines.append("")

    lines.append("## 3. 评分者间一致性（加权 κ）\n")
    if hasattr(reliability, "overall_kappa"):
        kappa = reliability.overall_kappa
        gate = "达到" if kappa is not None and kappa >= 0.60 else "**未达到**"
        lines.append(f"- 总体加权 κ = **{kappa:.3f}**（预注册门槛 0.60，{gate}）")
        lines.append(f"- 配对事件数：{reliability.n_pairs}")
        if getattr(reliability, "dimension_kappas", None):
            lines.append("")
            lines.append("| 维度 | κ |")
            lines.append("|---|---:|")
            for dimension, value in reliability.dimension_kappas.items():
                lines.append(f"| {dimension} | {value:.3f} |")
        if kappa is not None and kappa < 0.60:
            lines.append("")
            lines.append("> κ 未达门槛时，按量规应先复核锚点与任务说明，再谈条件间比较；"
                         "此时的条件均值只能作为描述，不作为结论。")
    else:
        lines.append(str(reliability))
    lines.append("")

    lines.append("## 4. 预注册的主比较：C4 vs C1\n")
    if "C4" in final and "C1" in final and len(final["C4"]) > 1 and len(final["C1"]) > 1:
        diff, low, high = bootstrap_diff(final["C4"], final["C1"])
        p_value = permutation_p(final["C4"], final["C1"])
        lines.append(f"- 差值（C4 − C1）= **{diff:+.3f}**，95% 自助 CI [{low:+.3f}, {high:+.3f}]")
        lines.append(f"- 置换检验 p = {p_value:.4f}（双侧，未校正）")
        lines.append("")
        if low <= 0 <= high:
            lines.append("> 区间跨过 0：在本子集上**没有**检出 C4 与 C1 的差异。这只说明 n=24 不足以分辨"
                         "小幅差异，**不等于**证明两者一样好。")
        else:
            lines.append("> 区间未跨 0：在本子集上 C4 与 C1 存在方向一致的差异。仍需注意 n=24 与"
                         "抽样范围，结论不外推到全部样本。")
    else:
        lines.append("评分未完成，暂无法进行主比较。")
    lines.append("")

    lines.append("## 5. 次要比较（探索性，Holm 校正）\n")
    secondary: dict[str, float] = {}
    if "C4" in final:
        for condition in ("C2", "C3"):
            if condition in final and len(final[condition]) > 1:
                secondary[f"C4 vs {condition}"] = permutation_p(final["C4"], final[condition])
    if secondary:
        adjusted = holm(secondary)
        lines.append("| 比较 | 原始 p | Holm p |")
        lines.append("|---|---:|---:|")
        for name, raw in secondary.items():
            lines.append(f"| {name} | {raw:.4f} | {adjusted[name]:.4f} |")
        lines.append("")
        lines.append("> 探索性比较不构成主结论；Holm 校正后的 p 值只能在预注册主比较之外作参考。")
    else:
        lines.append("样本不足，未进行次要比较。")
    lines.append("")

    lines.append("## 6. 不能从这个子集得出的结论\n")
    lines.append("- 不能写「真人读者显著偏好 C4」：n=24、每条件 6，未检出差异也不构成「无偏好」的证据；")
    lines.append("- 不能把子集均值当作全部 456 个样本的均值；")
    lines.append("- 不能省略「先导性、样本量小」这一限定；")
    lines.append("- 不能把本报告的 κ 用作评分者专业性的证明；")
    lines.append("- 不能在本报告未完成（缺评分者）时用占位或补写数据填充。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("subset.sqlite3"))
    parser.add_argument("--key", type=Path, default=Path("key_sealed.json"))
    parser.add_argument("--log", type=Path, default=Path("selection_log.json"))
    parser.add_argument("--out", type=Path, default=Path("analysis/REPORT.md"))
    args = parser.parse_args()

    events = load_events(args.db)
    key = json.loads(args.key.read_text(encoding="utf-8"))
    meta = json.loads(args.log.read_text(encoding="utf-8")) if args.log.exists() else {}
    report = build_report(events, key, meta)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
