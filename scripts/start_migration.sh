#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

BATCH_SIZE="${1:-1000}"
SEED_MODE="${2:-csv}"
SYNTHETIC_COUNT="${3:-1000}"

if [[ -n "${MIGRATEX_API_URL:-}" ]]; then
  echo "[MigrateX] Seeding via API at $MIGRATEX_API_URL..."
  curl -sf -X POST "$MIGRATEX_API_URL/sources/seed" \
    -H "Content-Type: application/json" \
    -d "{\"mode\": \"$SEED_MODE\", \"synthetic_count\": $SYNTHETIC_COUNT, \"clear_existing\": true}"
  echo ""
  JOB_JSON="$(curl -sf -X POST "$MIGRATEX_API_URL/migrations" \
    -H "Content-Type: application/json" \
    -d "{\"source\": \"legacy_db\", \"target\": \"modern_db\", \"batch_size\": $BATCH_SIZE}")"
  echo "[MigrateX] Created job: $JOB_JSON"
  JOB_ID="$("$PYTHON_BIN" -c 'import json,sys; print(json.loads(sys.argv[1])["job_id"])' "$JOB_JSON")"
  curl -sf -X POST "$MIGRATEX_API_URL/migrations/$JOB_ID/start?background=false"
  echo ""
else
  echo "[MigrateX] Seeding source database (mode=$SEED_MODE)..."
  "$PYTHON_BIN" -m src.cli seed --mode "$SEED_MODE" --count "$SYNTHETIC_COUNT"
  echo "[MigrateX] Running migration job (batch_size=$BATCH_SIZE)..."
  "$PYTHON_BIN" -m src.cli migrate --batch-size "$BATCH_SIZE"
fi
