#!/usr/bin/env bash
# Load provider credentials from local files without printing their values.
# This file is sourced by run_formal.sh and run_formal_checks.sh.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -z "${DEEPSEEK_API_KEY:-}" && -f "$PROJECT_ROOT/API" ]]; then
  DEEPSEEK_BASE_URL="$(grep -E '^https?://' "$PROJECT_ROOT/API" | head -n 1 || true)"
  DEEPSEEK_API_KEY="$(grep -E '^sk-' "$PROJECT_ROOT/API" | head -n 1 || true)"
  export DEEPSEEK_BASE_URL DEEPSEEK_API_KEY
fi

SILICONFLOW_ENV_FILE="${SILICONFLOW_ENV_FILE:-/Users/jerrywu/Documents/jrjs/.env}"
if [[ -z "${SILICONFLOW_API_KEY:-}" && -f "$SILICONFLOW_ENV_FILE" ]]; then
  SILICONFLOW_BASE_URL="$(grep -E '^OPENAI_BASE_URL=' "$SILICONFLOW_ENV_FILE" | head -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)"
  SILICONFLOW_API_KEY="$(grep -E '^OPENAI_API_KEY=' "$SILICONFLOW_ENV_FILE" | head -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)"
  export SILICONFLOW_BASE_URL SILICONFLOW_API_KEY
fi

if [[ -z "${DEEPSEEK_API_KEY:-}" ]]; then
  echo "DeepSeek judge credential is missing (expected $PROJECT_ROOT/API)" >&2
  return 1 2>/dev/null || exit 1
fi
if [[ -z "${SILICONFLOW_API_KEY:-}" ]]; then
  echo "SiliconFlow tested-model credential is missing (expected $SILICONFLOW_ENV_FILE)" >&2
  return 1 2>/dev/null || exit 1
fi
