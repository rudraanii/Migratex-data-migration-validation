#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTEST_BIN="${PYTEST_BIN:-$ROOT_DIR/venv/bin/pytest}"
if [[ ! -x "$PYTEST_BIN" ]]; then
  PYTEST_BIN="$(command -v pytest)"
fi

mkdir -p reports
echo "[MigrateX] Running full regression, unit, integration, and API suite..."
"$PYTEST_BIN" -v \
  --cov=src \
  --cov-report=term-missing \
  --html=reports/pytest-report.html \
  --self-contained-html \
  --alluredir=reports/allure-results
