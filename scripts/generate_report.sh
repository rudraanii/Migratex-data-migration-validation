#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

JOB_ID="${1:-MIG-001}"
OUTPUT_DIR="${2:-reports}"

echo "[MigrateX] Generating JSON & HTML quality reports for $JOB_ID..."
"$PYTHON_BIN" -m src.cli report "$JOB_ID" --output-dir "$OUTPUT_DIR"
