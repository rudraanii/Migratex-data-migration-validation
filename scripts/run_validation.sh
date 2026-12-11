#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

JOB_ID="${1:-MIG-001}"

if [[ -n "${MIGRATEX_API_URL:-}" ]]; then
  echo "[MigrateX] Triggering independent validation for $JOB_ID via API..."
  curl -sf -X POST "$MIGRATEX_API_URL/migrations/$JOB_ID/validate"
  echo ""
else
  echo "[MigrateX] Running independent DB-to-DB validation for $JOB_ID..."
  "$PYTHON_BIN" -m src.cli validate --job-id "$JOB_ID"
fi
