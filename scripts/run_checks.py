from __future__ import annotations

import argparse
import json
from pathlib import Path

from adaptive_constraints.checks import run_deterministic_checks
from adaptive_constraints.config import load_task
from adaptive_constraints.judge import run_model_checks
from adaptive_constraints.model_client import ModelClient
from adaptive_constraints.reconcile import reconcile_checks
from adaptive_constraints.runner import DEFAULT_CONFIG, DEFAULT_TASKS, _task_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic and optional semantic checks for a run directory.")
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--model-checks", action="store_true", help="also call the configured judge model")
    args = parser.parse_args()

    manifest_lines = [line for line in (args.run_dir / "manifest.json").read_text(encoding="utf-8").splitlines() if line.strip()]
    if not manifest_lines:
        parser.error("run manifest is empty")
    manifest = json.loads(manifest_lines[0])
    task = load_task(_task_path(str(manifest["task_id"]), args.tasks_dir))
    client = ModelClient() if args.model_checks else None
    for response_path in sorted(args.run_dir.glob("round-*.response.json")):
        payload = json.loads(response_path.read_text(encoding="utf-8"))
        if payload.get("error") or "text" not in payload:
            continue
        deterministic = run_deterministic_checks(task, str(payload["text"]))
        report: dict[str, object] = {"deterministic": deterministic.to_dict()}
        if args.model_checks and client is not None:
            model = run_model_checks(task, str(payload["text"]), client, config_path=args.config)
            report["model"] = model.to_dict()
            report["reconciled"] = reconcile_checks(deterministic, model).to_dict()
        output = response_path.with_name(response_path.name.replace(".response.json", ".checks.json"))
        if output.exists():
            attempt = 2
            while True:
                candidate = response_path.with_name(response_path.name.replace(".response.json", f".attempt-{attempt}.checks.json"))
                if not candidate.exists():
                    output = candidate
                    break
                attempt += 1
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
