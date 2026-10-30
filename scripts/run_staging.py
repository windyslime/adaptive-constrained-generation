"""Build a complete synthetic staging fixture for the artifact contract.

This script never contacts a model API.  It uses a deterministic fake client to
exercise the real runner and writes 456 runs / 2904 rounds into a temporary
directory.  The same reproducibility verifier can then be run with
``--require-complete-matrix``.

Example:
    PYTHONPATH=src python3 scripts/run_staging.py --clean
    PYTHONPATH=src python3 scripts/verify_reproducibility.py \
      --manifest /tmp/adaptive-formal-staging/manifest.json \
      --run-root /tmp/adaptive-formal-staging --require-complete-matrix
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

from adaptive_constraints.config import load_experiment_config
from adaptive_constraints.model_client import ModelResponse
from adaptive_constraints.runner import DEFAULT_CONFIG, DEFAULT_TASKS, run_task
from adaptive_constraints.validate_corpus import validate_corpus

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeClient:
    """Deterministic stand-in that returns local JSON without network access."""

    api_key = None

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, messages, model, seed):
        self.calls += 1
        return ModelResponse(
            text=f"stub draft {self.calls}",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            request_id=f"stub-{self.calls}",
            raw_response={"id": f"stub-{self.calls}", "model": model.name, "choices": [{"message": {"content": "stub"}}]},
            elapsed_ms=1,
            model_id=model.id,
            temperature=model.temperature,
            max_output_tokens=model.max_output_tokens,
            seed=seed,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--tasks-dir", type=Path, default=DEFAULT_TASKS)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "adaptive-formal-staging",
    )
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()

    if args.clean and args.output_dir.exists():
        shutil.rmtree(args.output_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    config = load_experiment_config(args.config)
    tasks = validate_corpus(args.tasks_dir, PROJECT_ROOT / "configs" / "schemas" / "task.schema.json")
    client = FakeClient()
    started = time.time()
    count = 0
    for task in tasks:
        for condition in config.conditions:
            for model in config.models:
                for repetition in range(1, task.repetitions + 1):
                    manifest = run_task(
                        task.id,
                        condition,
                        model.id,
                        repetition,
                        args.output_dir,
                        client=client,
                        config_path=args.config,
                        tasks_root=args.tasks_dir,
                    )
                    if manifest.status != "completed":
                        raise SystemExit(
                            f"staging run failed: {task.id} {condition} {model.id} r{repetition} {manifest.status}"
                        )
                    count += 1
        print(json.dumps({"task_id": task.id, "runs": count, "calls": client.calls}), flush=True)
    print(
        json.dumps(
            {
                "runs": count,
                "calls": client.calls,
                "elapsed_s": round(time.time() - started, 1),
                "output_dir": str(args.output_dir),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
