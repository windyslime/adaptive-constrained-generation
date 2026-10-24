from __future__ import annotations

import argparse
import json
from pathlib import Path

from adaptive_constraints.config import load_experiment_config, load_task
from adaptive_constraints.runner import DEFAULT_CONFIG, DEFAULT_OUTPUT, DEFAULT_TASKS, _model, _task_path, run_task


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one reproducible adaptive-constraint experiment.")
    parser.add_argument("--task", required=True)
    parser.add_argument("--condition", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--repetition", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force-new-run", action="store_true")
    parser.add_argument("--max-retries", type=int, default=2)
    args = parser.parse_args()

    config = load_experiment_config(args.config)
    task = load_task(_task_path(args.task, args.tasks_dir))
    model = _model(config, args.model)
    if args.condition not in config.conditions:
        parser.error(f"unknown condition: {args.condition}")
    if not 1 <= args.repetition <= len(model.seeds):
        parser.error(f"repetition must be between 1 and {len(model.seeds)}")
    plan = {
        "task_id": task.id,
        "condition_id": args.condition,
        "model_id": model.id,
        "model": model.name,
        "repetition": args.repetition,
        "round_count": task.round_count,
        "temperature": model.temperature,
        "max_output_tokens": model.max_output_tokens,
        "seed": model.seeds[args.repetition - 1],
        "output_dir": str(args.output_dir),
    }
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    manifest = run_task(
        args.task,
        args.condition,
        args.model,
        args.repetition,
        args.output_dir,
        config_path=args.config,
        tasks_root=args.tasks_dir,
        resume=args.resume,
        force_new_run=args.force_new_run,
        max_retries=args.max_retries,
    )
    print(json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2))
    return 0 if manifest.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
