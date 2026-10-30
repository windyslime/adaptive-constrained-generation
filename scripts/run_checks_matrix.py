"""Run deterministic checks (and optional judge checks) over a whole run root.

This is the batch counterpart of ``scripts/run_checks.py``.  Deterministic
checks are local and make no model calls.  ``--model-checks`` adds the
same-source auxiliary judge call for every available response; the judge is not
an independent rater and conflicts must remain visible for human review.

Example:
    PYTHONPATH=src python3 scripts/run_checks_matrix.py \
      --run-root results/formal/runs
    PYTHONPATH=src python3 scripts/run_checks_matrix.py \
      --run-root results/formal/runs --model-checks
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import time
from pathlib import Path

from adaptive_constraints.checks import run_deterministic_checks
from adaptive_constraints.config import load_task
from adaptive_constraints.judge import run_model_checks
from adaptive_constraints.model_client import ModelClient
from adaptive_constraints.reconcile import reconcile_checks
from adaptive_constraints.runner import DEFAULT_CONFIG, DEFAULT_TASKS, _task_path


def _last_manifest_record(run_dir: Path) -> dict[str, object]:
    lines = [line for line in (run_dir / "manifest.json").read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"empty run manifest: {run_dir}")
    return json.loads(lines[-1])


def _checks_path(response_path: Path) -> Path:
    output = response_path.with_name(response_path.name.replace(".response.json", ".checks.json"))
    if not output.exists():
        return output
    attempt = 2
    while True:
        candidate = response_path.with_name(
            response_path.name.replace(".response.json", f".attempt-{attempt}.checks.json")
        )
        if not candidate.exists():
            return candidate
        attempt += 1


def _check_run(run_dir: Path, args, client):
    checked = 0
    try:
        manifest = _last_manifest_record(run_dir)
        task = load_task(_task_path(str(manifest["task_id"]), args.tasks_dir))
        for response_path in sorted(run_dir.glob("round-*.response.json")):
            payload = json.loads(response_path.read_text(encoding="utf-8"))
            if payload.get("error") or "text" not in payload:
                continue
            base_checks = response_path.with_name(response_path.name.replace(".response.json", ".checks.json"))
            if args.model_checks and base_checks.exists() and not args.recheck:
                existing = json.loads(base_checks.read_text(encoding="utf-8"))
                if existing.get("model") and existing.get("reconciled"):
                    checked += 1
                    continue
            deterministic = run_deterministic_checks(task, str(payload["text"]))
            report: dict[str, object] = {"deterministic": deterministic.to_dict()}
            if args.model_checks and client is not None:
                model = None
                for attempt in range(3):
                    model = run_model_checks(task, str(payload["text"]), client, config_path=args.config)
                    if model.error is None:
                        break
                    if attempt < 2:
                        time.sleep(min(2 ** attempt, 8))
                assert model is not None
                report["model"] = model.to_dict()
                report["reconciled"] = reconcile_checks(deterministic, model).to_dict()
            output = base_checks if args.model_checks else _checks_path(response_path)
            temporary = output.with_suffix(output.suffix + ".tmp")
            temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(output)
            checked += 1
        return (
            {
                "event": "run_checked",
                "run_id": run_dir.name,
                "task_id": manifest.get("task_id"),
                "model_checks": args.model_checks,
                "rounds": checked,
            },
            checked,
            0,
        )
    except Exception as exc:  # keep one bad run visible without stopping the matrix
        return (
            {
                "event": "run_error",
                "run_id": run_dir.name,
                "rounds": checked,
                "error": f"{type(exc).__name__}: {exc}",
            },
            checked,
            1,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--model-checks", action="store_true", help="also call the independent judge")
    parser.add_argument("--recheck", action="store_true", help="re-run judge checks even if a model report exists")
    parser.add_argument("--limit", type=int, default=None, help="limit number of run directories")
    parser.add_argument("--workers", type=int, default=1, help="parallel run-directory workers")
    parser.add_argument("--stop-on-error", action="store_true")
    parser.add_argument("--continue-on-error", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    run_dirs = sorted(
        path for path in args.run_root.iterdir() if path.is_dir() and (path / "manifest.json").exists()
    )
    if args.limit is not None:
        run_dirs = run_dirs[: args.limit]
    client = ModelClient() if args.model_checks else None
    failures = 0
    checked = 0
    started = time.time()
    workers = max(1, args.workers)

    if workers == 1:
        for run_dir in run_dirs:
            event, rounds, failed = _check_run(run_dir, args, client)
            checked += rounds
            failures += failed
            event["checked_rounds_total"] = checked
            event["elapsed_s"] = round(time.time() - started, 1)
            print(json.dumps(event, ensure_ascii=False), flush=True)
            if failed and args.stop_on_error:
                return 1
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_check_run, run_dir, args, client): run_dir for run_dir in run_dirs}
            for future in concurrent.futures.as_completed(futures):
                event, rounds, failed = future.result()
                checked += rounds
                failures += failed
                event["checked_rounds_total"] = checked
                event["elapsed_s"] = round(time.time() - started, 1)
                print(json.dumps(event, ensure_ascii=False), flush=True)
                if failed and args.stop_on_error:
                    for pending in futures:
                        pending.cancel()
                    return 1

    print(
        json.dumps(
            {
                "event": "checks_finished",
                "runs": len(run_dirs),
                "checked_rounds": checked,
                "failures": failures,
                "model_checks": args.model_checks,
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
