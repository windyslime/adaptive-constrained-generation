"""Verify experiment inputs and saved artifacts without model calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from adaptive_constraints.reproducibility import (
    ReproducibilityError,
    verify_artifact_integrity,
    verify_experiment_inputs,
    verify_matrix_completeness,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs" / "experiment.json")
    parser.add_argument("--task-index", type=Path, default=PROJECT_ROOT / "data" / "tasks" / "index.json")
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "results" / "runs" / "manifest.json")
    parser.add_argument("--run-root", type=Path, default=PROJECT_ROOT / "results" / "runs")
    parser.add_argument(
        "--require-complete-matrix",
        action="store_true",
        help="require one completed run for every task x condition x model x repetition cell",
    )
    args = parser.parse_args()

    try:
        inputs = verify_experiment_inputs(args.config, args.task_index, args.manifest)
        artifacts = verify_artifact_integrity(args.run_root)
        matrix = (
            verify_matrix_completeness(args.run_root, args.config, args.task_index)
            if args.require_complete_matrix
            else None
        )
    except ReproducibilityError as exc:
        print(json.dumps({"ok": False, "issues": list(exc.issues)}, ensure_ascii=False, indent=2))
        return 1
    report = {
        "ok": True,
        "inputs": inputs.to_dict(),
        "artifacts": artifacts.to_dict(),
        "matrix": matrix.to_dict() if matrix is not None else None,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
