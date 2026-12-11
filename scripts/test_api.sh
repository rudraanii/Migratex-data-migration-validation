#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

UVICORN_PID=""
TMP_DB_DIR=""

cleanup() {
  if [[ -n "$UVICORN_PID" ]]; then
    kill "$UVICORN_PID" 2>/dev/null || true
    wait "$UVICORN_PID" 2>/dev/null || true
  fi
  if [[ -n "$TMP_DB_DIR" && -d "$TMP_DB_DIR" ]]; then
    rm -rf "$TMP_DB_DIR"
  fi
}
trap cleanup EXIT

if [[ -n "${MIGRATEX_API_URL:-}" ]]; then
  BASE_URL="$MIGRATEX_API_URL"
else
  PORT="${MIGRATEX_TEST_PORT:-8766}"
  BASE_URL="http://127.0.0.1:$PORT"
  TMP_DB_DIR="$(mktemp -d)"
  export MIGRATEX_LEGACY_DB_URL="sqlite:///$TMP_DB_DIR/legacy.sqlite"
  export MIGRATEX_MODERN_DB_URL="sqlite:///$TMP_DB_DIR/modern.sqlite"
  export MIGRATEX_METADATA_DB_URL="sqlite:///$TMP_DB_DIR/metadata.sqlite"

  echo "[MigrateX API Test] Starting ephemeral uvicorn on $BASE_URL..."
  "$PYTHON_BIN" -m uvicorn src.api.main:app --host 127.0.0.1 --port "$PORT" >/dev/null 2>&1 &
  UVICORN_PID=$!

  for _ in $(seq 1 30); do
    if curl -sf "$BASE_URL/health" >/dev/null; then
      break
    fi
    sleep 0.5
  done
fi

assert_status() {
  local expected="$1"
  local actual="$2"
  local label="$3"
  if [[ "$actual" != "$expected" ]]; then
    echo "[FAIL] $label: expected HTTP $expected, got HTTP $actual" >&2
    exit 1
  fi
  echo "[PASS] $label (HTTP $actual)"
}

echo "1) Checking /health and / dashboard..."
DASH_CODE="$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/")"
assert_status "200" "$DASH_CODE" "GET / (dashboard)"
HEALTH_CODE="$(curl -s -o /tmp/migratex_health.json -w "%{http_code}" "$BASE_URL/health")"
assert_status "200" "$HEALTH_CODE" "GET /health"
cat /tmp/migratex_health.json && echo ""

echo "2) Seeding source database via /sources/seed..."
SEED_CODE="$(curl -s -o /tmp/migratex_seed.json -w "%{http_code}" -X POST "$BASE_URL/sources/seed" \
  -H "Content-Type: application/json" \
  -d '{"mode": "csv", "csv_path": "data/source/customers_source.csv", "clear_existing": true}')"
assert_status "200" "$SEED_CODE" "POST /sources/seed"

echo "3) Creating migration job via POST /migrations..."
CREATE_CODE="$(curl -s -o /tmp/migratex_create.json -w "%{http_code}" -X POST "$BASE_URL/migrations" \
  -H "Content-Type: application/json" \
  -d '{"source": "legacy_db", "target": "modern_db", "batch_size": 10, "max_retries": 3, "backoff_seconds": 0.05}')"
assert_status "201" "$CREATE_CODE" "POST /migrations"
JOB_ID="$("$PYTHON_BIN" -c 'import json; print(json.load(open("/tmp/migratex_create.json"))["job_id"])')"
echo "   Created job_id=$JOB_ID"

echo "4) Starting migration via POST /migrations/$JOB_ID/start..."
START_CODE="$(curl -s -o /tmp/migratex_start.json -w "%{http_code}" -X POST "$BASE_URL/migrations/$JOB_ID/start?background=false")"
assert_status "200" "$START_CODE" "POST /migrations/{id}/start"

echo "5) Checking job status via GET /migrations/$JOB_ID..."
STATUS_CODE="$(curl -s -o /tmp/migratex_status.json -w "%{http_code}" "$BASE_URL/migrations/$JOB_ID")"
assert_status "200" "$STATUS_CODE" "GET /migrations/{id}"
JOB_STATUS="$("$PYTHON_BIN" -c 'import json; print(json.load(open("/tmp/migratex_status.json"))["status"])')"
echo "   Job status=$JOB_STATUS"

echo "6) Running independent validation via POST /migrations/$JOB_ID/validate..."
VAL_CODE="$(curl -s -o /tmp/migratex_validate.json -w "%{http_code}" -X POST "$BASE_URL/migrations/$JOB_ID/validate")"
assert_status "200" "$VAL_CODE" "POST /migrations/{id}/validate"
VAL_STATUS="$("$PYTHON_BIN" -c 'import json; print(json.load(open("/tmp/migratex_validate.json"))["status"])')"
echo "   Validation status=$VAL_STATUS"

echo "7) Fetching quality report via GET /migrations/$JOB_ID/report..."
REP_CODE="$(curl -s -o /tmp/migratex_report.json -w "%{http_code}" "$BASE_URL/migrations/$JOB_ID/report")"
assert_status "200" "$REP_CODE" "GET /migrations/{id}/report"

echo "8) Negative check: invalid job ID returns 404..."
NOT_FOUND_CODE="$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/migrations/MIG-DOES-NOT-EXIST")"
assert_status "404" "$NOT_FOUND_CODE" "GET /migrations/MIG-DOES-NOT-EXIST"

echo "9) Negative check: invalid payload (batch_size=0) returns 422..."
INVALID_PAYLOAD_CODE="$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE_URL/migrations" \
  -H "Content-Type: application/json" \
  -d '{"source": "legacy_db", "target": "modern_db", "batch_size": 0}')"
assert_status "422" "$INVALID_PAYLOAD_CODE" "POST /migrations (invalid batch_size)"

rm -f /tmp/migratex_health.json /tmp/migratex_seed.json /tmp/migratex_create.json \
      /tmp/migratex_start.json /tmp/migratex_status.json /tmp/migratex_validate.json \
      /tmp/migratex_report.json

echo "[MigrateX API Test] All curl checks passed."
