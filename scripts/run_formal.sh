#!/usr/bin/env bash
# Run or resume the frozen v2.0 matrix (GLM-4.5-Air via SiliconFlow).
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/load_credentials.sh

exec env PYTHONPATH=src python3 scripts/run_matrix.py \
  --config configs/experiment.json \
  --output-dir results/formal/runs \
  "$@"
