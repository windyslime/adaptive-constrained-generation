"""Run the frozen experiment matrix with resumable, append-only artifacts.

Examples:
    PYTHONPATH=src python3 scripts/run_matrix.py --dry-run
    PYTHONPATH=src python3 scripts/run_matrix.py --output-dir results/formal/runs

The script never prints or stores API credentials.  Credentials are read by
``ModelClient`` from ``DEEPSEEK_API_KEY``/``DEEPSEEK_BASE_URL`` (or the legacy
``SILICONFLOW_*`` names).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import time
from pathlib import Path

from adaptive_constraints.config import load_experiment_config
from adaptive_constraints.model_client import ModelClient
from adaptive_constraints.runner import (
    DEFAULT_CONFIG,
    DEFAULT_OUTPUT,
    DEFAULT_TASKS,
    _model,
    run_task,
)
from adaptive_constraints.validate_corpus import validate_corpus


def _plans(config, tasks, conditions: list[str], model_ids: list[str]):
    for task in tasks:
        for condition in conditions:
            for model_id in model_ids:
                model = _model(config, model_id)
                for repetition in range(1, task.repetitions + 1):
                    yield {
                        "task_id": task.id,
                        "condition_id": condition,
                        "model_id": model.id,
                        "model": model.name,
                        "repetition": repetition,
                        "round_count": task.round_count,
                        "temperature": model.temperature,
                        "max_output_tokens": model.max_output_tokens,
                        "seed": model.seeds[repetition - 1],
                    }


def _run_one(index, plan, args, client):
    try:
        manifest = run_task(
            plan["task_id"],
            plan["condition_id"],
            plan["model_id"],
            plan["repetition"],
            args.output_dir,
            client=client,
            config_path=args.config,
            tasks_root=args.tasks_dir,
            resume=args.resume,
            force_new_run=args.force_new_run,
            max_retries=args.max_retries,
        )
        status = manifest.status
        event = {
            "event": "run_finished",
            "index": index,
            "status": status,
            "run_id": manifest.run_id,
            "task_id": manifest.task_id,
            "condition_id": manifest.condition_id,
            "model_id": manifest.model_id,
            "repetition": manifest.repetition,
        }
        return event, status == "completed"
    except Exception as exc:  # keep the failure visible without credentials
        message = str(exc)
        if client.api_key:
            message = message.replace(client.api_key, "[REDACTED]")
        return (
            {
                "event": "run_error",
                "index": index,
                "task_id": plan["task_id"],
                "condition_id": plan["condition_id"],
                "model_id": plan["model_id"],
                "repetition": plan["repetition"],
                "error": type(exc).__name__ + ": " + message,
            },
            False,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--conditions", nargs="+", default=None)
    parser.add_argument("--models", nargs="+", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--force-new-run", action="store_true")
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--start-at", type=int, default=0, help="zero-based plan offset")
    parser.add_argument("--workers", type=int, default=1, help="parallel run workers")
    parser.add_argument("--stop-on-error", action="store_true", help="cancel pending plans on first failure")
    parser.add_argument("--continue-on-error", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    config = load_experiment_config(args.config)
    tasks = validate_corpus(args.tasks_dir, Path(__file__).resolve().parents[1] / "configs" / "schemas" / "task.schema.json")
    conditions = args.conditions or list(config.conditions)
    unknown_conditions = sorted(set(conditions) - set(config.conditions))
    if unknown_conditions:
        parser.error(f"unknown conditions: {unknown_conditions}")
    configured_models = [model.id for model in config.models]
    model_ids = args.models or configured_models
    unknown_models = sorted(set(model_ids) - set(configured_models))
    if unknown_models:
        parser.error(f"unknown model IDs: {unknown_models}")

    plans = list(_plans(config, tasks, conditions, model_ids))
    selected = plans[args.start_at :]
    if args.limit is not None:
        selected = selected[: args.limit]
    config_sha256 = hashlib.sha256(args.config.read_bytes()).hexdigest()
    print(
        json.dumps(
            {
                "event": "matrix_start",
                "config_sha256": config_sha256,
                "total_plans": len(plans),
                "selected_plans": len(selected),
                "conditions": conditions,
                "models": model_ids,
                "rounds": sum(plan["round_count"] for plan in selected),
                "dry_run": args.dry_run,
                "output_dir": str(args.output_dir),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    if args.dry_run:
        for plan in selected:
            print(json.dumps(plan, ensure_ascii=False, sort_keys=True), flush=True)
        return 0

    client = ModelClient()
    failures = 0
    started = time.time()
    workers = max(1, args.workers)
    indexed = list(enumerate(selected, start=args.start_at + 1))

    if workers == 1:
        for index, plan in indexed:
            event, ok = _run_one(index, plan, args, client)
            event["elapsed_s"] = round(time.time() - started, 1)
            print(json.dumps(event, ensure_ascii=False), flush=True)
            if not ok:
                failures += 1
                if args.stop_on_error:
                    print(json.dumps({"event": "stopped_on_error", "failures": failures}, ensure_ascii=False), flush=True)
                    return 1
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_run_one, index, plan, args, client): (index, plan)
                for index, plan in indexed
            }
            try:
                for future in concurrent.futures.as_completed(futures):
                    event, ok = future.result()
                    event["elapsed_s"] = round(time.time() - started, 1)
                    print(json.dumps(event, ensure_ascii=False), flush=True)
                    if not ok:
                        failures += 1
                        if args.stop_on_error:
                            for pending in futures:
                                pending.cancel()
                            print(json.dumps({"event": "stopped_on_error", "failures": failures}, ensure_ascii=False), flush=True)
                            break
            except KeyboardInterrupt:
                print(json.dumps({"event": "interrupted", "failures": failures}, ensure_ascii=False), flush=True)
                for pending in futures:
                    pending.cancel()
                return 130

    print(
        json.dumps(
            {
                "event": "matrix_finished",
                "selected_plans": len(selected),
                "failures": failures,
                "workers": workers,
                "elapsed_s": round(time.time() - started, 1),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
