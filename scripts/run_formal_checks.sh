#!/usr/bin/env bash
# Run deterministic and optional judge checks over the frozen v2.0 matrix.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/load_credentials.sh

exec env PYTHONPATH=src python3 scripts/run_checks_matrix.py \
  --config configs/experiment.json \
  --run-root results/formal/runs \
  "$@"
