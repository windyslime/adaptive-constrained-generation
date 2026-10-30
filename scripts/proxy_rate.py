"""Generate full-matrix AI proxy ratings (not human blind ratings).

Two independent proxy raters score the final output of every v2.0 run on the
five-dimension rubric.  Each sample gets an initial score (task + output only)
and a revised score after the reference draft and deterministic/judge evidence
are revealed.  Results are JSONL, one record per rater/phase.

This is an exploratory proxy analysis.  It must never be described as human
blind rating or as a substitute for the pre-registered human validity test.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from adaptive_constraints.config import load_task
from adaptive_constraints.domain import ModelSpec
from adaptive_constraints.model_client import ModelClient, ModelClientError
from adaptive_constraints.rubric import DIMENSIONS, common_total_score, get_rubric
from adaptive_constraints.runner import DEFAULT_CONFIG, DEFAULT_TASKS, _task_path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROXY_CONFIG = PROJECT_ROOT / "configs" / "proxy_raters.json"
DEFAULT_RUN_ROOT = PROJECT_ROOT / "results" / "formal" / "runs"
DEFAULT_OUT = PROJECT_ROOT / "results" / "formal" / "proxy_ratings"
PROVENANCE = "AI proxy rater; not a human blind rating; exploratory only"


def _load_specs() -> dict[str, ModelSpec]:
    payload = json.loads(PROXY_CONFIG.read_text(encoding="utf-8"))
    return {item["id"]: ModelSpec.model_validate(item) for item in payload["proxy_raters"]}


def _last_manifest_record(run_dir: Path) -> dict[str, object]:
    lines = [line for line in (run_dir / "manifest.json").read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"empty manifest: {run_dir}")
    return json.loads(lines[-1])


def _attempt(path: Path) -> int:
    match = re.search(r"\.attempt-(\d+)\.", path.name)
    return int(match.group(1)) if match else 1


def _final_response(run_dir: Path) -> Path:
    candidates = [path for path in run_dir.glob("round-*.response.json")]
    if not candidates:
        raise ValueError(f"no response files: {run_dir}")
    candidates.sort(key=lambda path: (int(re.match(r"round-(\d+)", path.name).group(1)), _attempt(path)))
    return candidates[-1]


def _checks_for(response_path: Path) -> dict[str, object] | None:
    path = response_path.with_name(response_path.name.replace(".response.json", ".checks.json"))
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _rubric_text(category: str) -> str:
    rubric = get_rubric(category)  # type: ignore[arg-type]
    lines = []
    for dimension in rubric.dimensions:
        anchors = "；".join(f"{index + 1}={text}" for index, text in enumerate(dimension.anchors))
        lines.append(f"- {dimension.dimension}：{anchors}")
    return "\n".join(lines)


def _evidence_text(checks: dict[str, object] | None) -> str:
    if not checks:
        return "无可用自动检查结果。"
    parts = []
    deterministic = checks.get("deterministic")
    if isinstance(deterministic, dict):
        parts.append(f"确定性检查：{deterministic.get('status')}")
        for item in (deterministic.get("results") or [])[:6]:
            if isinstance(item, dict):
                evidence = item.get("evidence") or []
                first = evidence[0] if isinstance(evidence, list) and evidence else ""
                parts.append(f"  - {item.get('id')} [{item.get('status')}] {first}")
    judge = checks.get("model")
    if isinstance(judge, dict):
        parts.append(f"judge 辅助检查：{judge.get('status')}；置信度={judge.get('confidence')}")
        for item in (judge.get("evidence") or [])[:4]:
            parts.append(f"  - {item}")
    reconciled = checks.get("reconciled")
    if isinstance(reconciled, dict):
        parts.append(f"合并结果：{reconciled.get('status')}；需人工复核={reconciled.get('needs_human_review')}")
    return "\n".join(parts)


def _initial_messages(task, text: str, category: str, sample_code: str) -> list[dict[str, str]]:
    rubric = _rubric_text(category)
    must = "\n".join(f"- {item}" for item in task.must_include) or "- 无"
    forbidden = "\n".join(f"- {item}" for item in task.forbidden) or "- 无"
    return [
        {
            "role": "system",
            "content": "你是 AI 代理评分者，不是人工评分者。严格按五维量规给 1--4 分，只返回 JSON，不要 Markdown。"
            'JSON 格式：{"scores":{"任务完成度":1,"结构与清晰度":1,"表达自然度":1,"风格一致性":1,"约束与修改忠实度":1},"notes":"证据与理由"}',
        },
        {
            "role": "user",
            "content": f"样本编号：{sample_code}\n任务标题：{task.title}\n输入材料：\n{task.input_material}\n"
            f"当前任务：\n{task.current_task}\n必须包含：\n{must}\n禁止事项：\n{forbidden}\n"
            f"评分量规：\n{rubric}\n候选文本：\n{text}\n"
            "这是初评，不要假设你看到了参考稿；只依据任务、材料、约束和候选文本打分。",
        },
    ]


def _final_messages(task, text: str, category: str, sample_code: str, initial: dict[str, int], checks: dict[str, object] | None) -> list[dict[str, str]]:
    rubric = _rubric_text(category)
    must = "\n".join(f"- {item}" for item in task.must_include) or "- 无"
    forbidden = "\n".join(f"- {item}" for item in task.forbidden) or "- 无"
    return [
        {
            "role": "system",
            "content": "你是 AI 代理评分者，不是人工评分者。参考稿和检查证据已揭示；请复评并只返回 JSON。"
            'JSON 格式：{"scores":{"任务完成度":1,"结构与清晰度":1,"表达自然度":1,"风格一致性":1,"约束与修改忠实度":1},"notes":"相对初评的调整理由"}',
        },
        {
            "role": "user",
            "content": f"样本编号：{sample_code}\n任务标题：{task.title}\n输入材料：\n{task.input_material}\n"
            f"当前任务：\n{task.current_task}\n必须包含：\n{must}\n禁止事项：\n{forbidden}\n"
            f"评分量规：\n{rubric}\n候选文本：\n{text}\n"
            f"你的初评分：{json.dumps(initial, ensure_ascii=False)}\n"
            f"参考稿：\n{task.reference_draft}\n"
            f"自动检查与 judge 证据：\n{_evidence_text(checks)}\n"
            "请复评；保留初评中仍然成立的判断，只在参考稿/证据要求时调整。",
        },
    ]


def _extract_json(raw: str) -> dict[str, object]:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in proxy output")
    payload = json.loads(text[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("proxy output must be a JSON object")
    return payload


def _normalise_scores(payload: dict[str, object]) -> tuple[dict[str, int], str]:
    scores_raw = payload.get("scores")
    if not isinstance(scores_raw, dict):
        raise ValueError("missing scores object")
    aliases = {
        "任务完成度": ("任务完成度", "task_completion"),
        "结构与清晰度": ("结构与清晰度", "structure_clarity"),
        "表达自然度": ("表达自然度", "expression_naturalness"),
        "风格一致性": ("风格一致性", "style_consistency"),
        "约束与修改忠实度": ("约束与修改忠实度", "constraint_fidelity"),
    }
    scores: dict[str, int] = {}
    for display, keys in aliases.items():
        value = None
        for key in keys:
            if key in scores_raw:
                value = scores_raw[key]
                break
        if isinstance(value, str) and value.strip().isdigit():
            value = int(value.strip())
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value or not 1 <= int(value) <= 4:
            raise ValueError(f"invalid score for {display}: {value!r}")
        scores[display] = int(value)
    notes = payload.get("notes", "")
    if not isinstance(notes, str):
        notes = str(notes)
    return scores, notes.strip()


def _score_once(client: ModelClient, model: ModelSpec, messages: list[dict[str, str]], attempts: int = 4):
    last_error = None
    for attempt in range(attempts):
        seed = model.seeds[0] + attempt
        try:
            extra = {"enable_thinking": False} if model.id == "proxy_qwen" else None
            response = client.generate(messages, model, seed, extra_payload=extra)
            payload = _extract_json(response.text)
            scores, notes = _normalise_scores(payload)
            return scores, notes, response
        except (ModelClientError, ValueError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            if "429" in last_error:
                time.sleep(min(10 * (attempt + 1), 60))
            elif attempt < attempts - 1:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(last_error or "proxy rating failed")


def _sample_plan(run_root: Path, tasks_root: Path, config_path: Path) -> list[dict[str, object]]:
    run_dirs = sorted(path for path in run_root.iterdir() if path.is_dir() and (path / "manifest.json").exists())
    plans = []
    for index, run_dir in enumerate(run_dirs, start=1):
        manifest = _last_manifest_record(run_dir)
        if manifest.get("status") != "completed":
            continue
        task = load_task(_task_path(str(manifest["task_id"]), tasks_root))
        response_path = _final_response(run_dir)
        response = json.loads(response_path.read_text(encoding="utf-8"))
        if response.get("error") or not isinstance(response.get("text"), str):
            continue
        plans.append(
            {
                "run_id": run_dir.name,
                "sample_code": f"SAMPLE-{index:03d}",
                "task": task,
                "text": response["text"],
                "checks": _checks_for(response_path),
            }
        )
    return plans


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rater", required=True, choices=["proxy_deepseek", "proxy_qwen"])
    parser.add_argument("--run-root", type=Path, default=DEFAULT_RUN_ROOT)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--recheck", action="store_true")
    args = parser.parse_args()

    specs = _load_specs()
    model = specs[args.rater]
    plans = _sample_plan(args.run_root, args.tasks_dir, args.config)
    if args.limit is not None:
        plans = plans[: args.limit]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / f"{args.rater}.jsonl"
    key_path = args.out_dir / "proxy_key.json"
    if not key_path.exists():
        key_path.write_text(
            json.dumps(
                {
                    "provenance": PROVENANCE,
                    "samples": {plan["sample_code"]: plan["run_id"] for plan in plans},
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    existing: dict[tuple[str, str], dict[str, object]] = {}
    if out_path.exists() and not args.recheck:
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            existing[(str(record.get("sample_id")), str(record.get("phase")))] = record

    client = ModelClient()

    def work(plan):
        sample_id = str(plan["run_id"])
        task = plan["task"]
        category = task.category
        initial = existing.get((sample_id, "initial"))
        final = existing.get((sample_id, "final"))
        records = []
        if initial is None:
            scores, notes, response = _score_once(
                client, model, _initial_messages(task, str(plan["text"]), category, str(plan["sample_code"]))
            )
            initial_record = {
                "sample_id": sample_id,
                "rater_id": args.rater,
                "phase": "initial",
                "scores": scores,
                "common_score": common_total_score(scores),
                "notes": notes,
                "provenance": PROVENANCE,
                "model": model.name,
                "config_id": model.id,
                "temperature": model.temperature,
                "seed": model.seeds[0],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "raw_text": response.text,
                "error": None,
            }
            records.append(initial_record)
            initial_scores = scores
        else:
            initial_scores = {key: int(value) for key, value in dict(initial.get("scores") or {}).items()}
        if final is None:
            scores, notes, response = _score_once(
                client,
                model,
                _final_messages(task, str(plan["text"]), category, str(plan["sample_code"]), initial_scores, plan["checks"]),
            )
            records.append(
                {
                    "sample_id": sample_id,
                    "rater_id": args.rater,
                    "phase": "final",
                    "scores": scores,
                    "initial_scores": initial_scores,
                    "common_score": common_total_score(scores),
                    "notes": notes,
                    "provenance": PROVENANCE,
                    "model": model.name,
                    "config_id": model.id,
                    "temperature": model.temperature,
                    "seed": model.seeds[0],
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "raw_text": response.text,
                    "error": None,
                }
            )
        return records

    failures = 0
    done = 0
    started = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(work, plan): plan for plan in plans}
        for future in as_completed(futures):
            plan = futures[future]
            try:
                records = future.result()
                with out_path.open("a", encoding="utf-8") as handle:
                    for record in records:
                        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                done += 1
            except Exception as exc:
                failures += 1
                print(json.dumps({"event": "rating_error", "run_id": plan["run_id"], "error": str(exc)}, ensure_ascii=False), flush=True)
            print(
                json.dumps(
                    {
                        "event": "rating_progress",
                        "rater": args.rater,
                        "done": done,
                        "failures": failures,
                        "total": len(plans),
                        "elapsed_s": round(time.time() - started, 1),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
    print(
        json.dumps(
            {"event": "rating_finished", "rater": args.rater, "done": done, "failures": failures, "total": len(plans)},
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
