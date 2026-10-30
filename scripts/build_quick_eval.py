#!/usr/bin/env python3
"""Build a 4-sample quick check: one sample per condition, single rater.

This is a *personal* read of four outputs, not a study. It exists so one person
can look at C1/C2/C3/C4 side by side in about 15 minutes on the same blind
platform. n=1 per condition means no kappa, no significance test, and no basis
for a preference claim; the package says so everywhere.

Usage:
    python3 scripts/build_quick_eval.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_constraints.scoring_db import ScoringDatabase  # noqa: E402

# One basic and one stress task per condition pair, so both task types appear.
CONDITION_CATEGORY = {"C1": "basic", "C2": "stress", "C3": "basic", "C4": "stress"}
DIMENSIONS = (
    "任务完成度",
    "结构与清晰度",
    "表达自然度",
    "风格一致性",
    "约束与修改忠实度",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def pick_four(design_path: Path, seed: int) -> list[dict]:
    cells: dict[str, dict] = {}
    for record in load_jsonl(design_path):
        cells[record["sample_id"]] = {
            "sample_id": record["sample_id"],
            "task_id": record["task_id"],
            "condition": record["condition"],
            "repetition": record["repetition"],
            "run_id": record["run_id"],
            "category": record["category"],
        }

    used_tasks: set[str] = set()
    picked: list[dict] = []
    for condition, category in CONDITION_CATEGORY.items():
        pool = sorted(
            (
                cell
                for cell in cells.values()
                if cell["condition"] == condition and cell["category"] == category
            ),
            key=lambda cell: cell["sample_id"],
        )
        rng = random.Random(f"{seed}:{condition}")
        rng.shuffle(pool)
        choice = None
        for cell in pool:  # prefer a task not already used
            if cell["task_id"] not in used_tasks:
                choice = cell
                break
        choice = choice or pool[0]
        used_tasks.add(choice["task_id"])
        picked.append(choice)
    return picked


def assign_ids(items: list[dict], seed: int) -> list[dict]:
    rng = random.Random(f"{seed}:ids")
    ordered = list(items)
    rng.shuffle(ordered)
    return [{**item, "public_id": f"Q-{index:02d}"} for index, item in enumerate(ordered, 1)]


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
    parser.add_argument("--out-dir", type=Path, default=ROOT / "work/quick-eval-4")
    parser.add_argument("--seed", type=int, default=4602)
    parser.add_argument("--force", action="store_true", help="rebuild even if ratings exist")
    args = parser.parse_args()

    packets = {record["sample_id"]: record for record in load_jsonl(args.packets)}
    evidence = {record["sample_id"]: record for record in load_jsonl(args.evidence)}
    chosen = assign_ids(pick_four(args.design, args.seed), args.seed)

    out_dir: Path = args.out_dir
    (out_dir / "artifacts").mkdir(parents=True, exist_ok=True)
    (out_dir / "analysis").mkdir(parents=True, exist_ok=True)

    with (out_dir / "artifacts" / "packets.jsonl").open("w", encoding="utf-8") as stream:
        for item in chosen:
            packet = packets[item["sample_id"]]
            stream.write(
                json.dumps(
                    {
                        "sample_id": item["public_id"],
                        "category": packet["category"],
                        "title": packet.get("task_title", ""),
                        "task_title": packet.get("task_title", ""),
                        "input_material": packet.get("input_material", ""),
                        "long_term_rules": packet.get("long_term_rules", []),
                        "current_task": packet.get("current_task", ""),
                        "editable_bounds": packet.get("editable_bounds", []),
                        "outputs": packet.get("outputs", []),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    db_path = out_dir / "quick.sqlite3"
    _refuse_to_drop_ratings(db_path, args.force)
    if db_path.exists():
        db_path.unlink()
    database = ScoringDatabase(db_path)
    for item in chosen:
        bundle = evidence[item["sample_id"]]
        database.register_sample(
            item["public_id"],
            category=packets[item["sample_id"]]["category"],
            reference_draft=bundle["reference_draft"],
            must_include=bundle["must_include"],
            forbidden=bundle["forbidden"],
        )

    key = {
        "status": "SEALED — open only after you have submitted all four ratings",
        "warning": "n=1 per condition: descriptive only, no kappa, no significance test",
        "seed": args.seed,
        "rows": [
            {
                "public_id": item["public_id"],
                "source_sample_id": item["sample_id"],
                "task_id": item["task_id"],
                "category": item["category"],
                "condition": item["condition"],
                "repetition": item["repetition"],
                "run_id": item["run_id"],
            }
            for item in chosen
        ],
    }
    (out_dir / "key_sealed.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")

    with (out_dir / "manifest.csv").open("w", encoding="utf-8", newline="") as stream:
        fields = ["public_id", "sample_id", "task_id", "category", "condition", "repetition", "run_id"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for item in chosen:
            writer.writerow({field: item[field] for field in fields})

    log = {
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "design": "one sample per condition; C1/C3 basic, C2/C4 stress; distinct tasks",
        "samples": len(chosen),
        "inputs": {
            "packets": {"path": str(args.packets), "sha256": sha256(args.packets)},
            "evidence": {"path": str(args.evidence), "sha256": sha256(args.evidence)},
            "design": {"path": str(args.design), "sha256": sha256(args.design)},
        },
    }
    (out_dir / "selection_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")

    (out_dir / "README.md").write_text(_readme(), encoding="utf-8")
    (out_dir / "analysis" / "quick_summary.py").write_text(_analysis_script(), encoding="utf-8")

    print(json.dumps(log, ensure_ascii=False, indent=2))
    print(f"\n写好了：{out_dir}")


def _readme() -> str:
    return """# 4 样本简评（单评分者，n=1/条件）

**这不是研究结果。** 4 个样本、1 名评分者、每个条件 1 个样本：
算不了 κ，做不了显著性检验，也不能支持“某个条件更好”的结论。
它的用途只有一个——让你自己把 C1/C2/C3/C4 并排看一遍，形成第一手观感。

## 开评

```bash
PYTHONPATH=src python3 scripts/serve_rater.py \\
  --artifacts work/quick-eval-4/artifacts \\
  --db work/quick-eval-4/quick.sqlite3
```

打开 `http://127.0.0.1:8000/rating`，用你自己的 ID（例如 `SYN-01`），对 `Q-01`–`Q-04`
每个样本：读任务 → 读各轮输出 → 五维 1–4 分 + 备注 → 提交初评 → 看揭示 → 提交复评。

- basic 样本 3 轮输出、stress 样本 9 轮，全部做完约 15 分钟。
- 编号与条件无关，不要试图猜哪个是 C4。
- **评完 4 个之前不要打开 `key_sealed.json`**（打开就没有盲评意义了）。

## 评完

```bash
cd work/quick-eval-4
python3 analysis/quick_summary.py          # 只看描述统计
# 然后再打开 key_sealed.json 对照条件
```

## 能拿它做什么

- 你自己对四种输出的直观判断（答辩被问“你到底看过没有”时，这是实话）；
- 平台的演示/截图；
- 决定要不要做规模更大、有预注册的正式盲评。

## 不能拿它做什么

- 不能写“人工评价显示 C4 最好”——1 个样本 1 个人，任何排序都可能是偶然；
- 不能当作 `docs/研究报告.md` 里 H4 的证据；
- 不能把 4 条记录说成“人工盲评结果”。

如果要对 H4 说话，需要的仍是 `work/blind-subset-24/` 那套预注册流程（2 名独立评分者、κ≥0.60）。
本包是它的一个更小的**演示**，不替代它。
"""


def _analysis_script() -> str:
    return '''#!/usr/bin/env python3
"""Describe the 4-sample quick check. No p-values: n=1 per condition."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_constraints.scoring_db import ScoringDatabase  # noqa: E402


def main() -> None:
    here = Path(__file__).resolve().parents[1]
    database = ScoringDatabase(here / "quick.sqlite3")
    key = json.loads((here / "key_sealed.json").read_text(encoding="utf-8"))
    role = {row["public_id"]: row for row in key["rows"]}

    events = database.events()
    if not events:
        print("还没有评分记录。")
        return

    print("样本  条件  阶段  共同总分")
    for event in sorted(events, key=lambda item: (item.sample_id, item.phase)):
        condition = role.get(event.sample_id, {}).get("condition", "?")
        print(f"{event.sample_id:5} {condition:5} {event.phase:6} {event.common_score:.2f}")

    finals = [e for e in events if e.phase == "final"]
    print(f"\\n完成 {len({e.sample_id for e in finals})}/4 个样本的复评。")
    print("\\n注意：每条件 1 个样本、1 名评分者。")
    print("· 无法计算评分者间一致性（κ 需要两名评分者）")
    print("· 无法做显著性检验（每格 n=1）")
    print("· 任何排序都可能是样本差异或偶然，不构成对 H4 的证据")
    if len(finals) < 4:
        print("\\n还有样本没评完，先别看条件对照。")


if __name__ == "__main__":
    main()
'''


if __name__ == "__main__":
    main()
