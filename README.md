# MigrateX — Automated Database Migration & Validation System

## Overview

**MigrateX** is an end-to-end automated database migration, orchestration, validation, reporting, and load-testing platform built on Python 3.12, FastAPI, SQLAlchemy, Alembic, PostgreSQL/SQLite, Pytest, Locust, and Docker.

It evolves the original file-based CSV/Excel/JSON ETL validation framework into a full migration management system while keeping 100% backward compatibility with existing file-based ETL pipelines and tests.

## Core Features

- **Database-to-Database Migration**: Extracts customer and account records from `legacy_db` (`legacy_customers`, `legacy_accounts`), applies schema mapping and standardization (`first_name` + `last_name` → `full_name`, `email_address` → `email`, `country_code` → `country`, `customer_status` → `status`, `total_spent` → `customer_tier`), and upserts idempotently into `modern_db` (`modern_customers`, `modern_accounts`).
- **Job Orchestration & Lifecycle Control**: Create migration jobs (`MIG-001`), start background worker execution, pause cleanly at batch boundaries, resume from committed checkpoints, detect failed/orphaned jobs, and roll back migrated records cleanly.
- **Batch-Wise Migration & Checkpointing**: Partitions large datasets (e.g., 100,000 customer records) into configurable batches (`PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `ROLLED_BACK`) and persists checkpoints (`last_completed_batch`, `last_customer_id`).
- **Recoverable Auto-Retry & Transactional Rollback**: Distinguishes transient recoverable failures (DB timeouts, connection loss, locks) from non-recoverable errors (constraint/schema failures), rolls back uncommitted batch transactions immediately on error, and retries recoverable failures with exponential backoff.
- **Independent Validation & QA Engine**: Independently queries `legacy_db` and `modern_db` to verify schema compliance, record reconciliation (missing/extra/field preservation), duplicate detection, data quality, transformation accuracy, aggregates, and foreign-key referential integrity.
- **Reporting & Gated Sign-Off**: Generates JSON and HTML migration quality reports with batch timelines, failed-record diagnostics, validation checklists, and a sign-off workflow that blocks approval unless all mandatory checks pass.
- **Performance & Load Testing**: Includes a reproducible 100k-record batch-size benchmark (`performance/benchmark.py`) and Locust API load tests (`performance/locustfile.py`).

## Architecture

```mermaid
flowchart TD
    API["Layer 1: FastAPI Control API & CLI"] --> ORCH["Layer 2: Orchestrator (JobManager, BatchProcessor, CheckpointManager, RetryManager)"]
    ORCH --> SRC["Layer 3A: Legacy Source DB (legacy_db / CSV)"]
    ORCH --> TGT["Layer 3B: Modern Target DB (modern_db)"]
    ORCH --> META["Metadata Store (Jobs, Batches, Checkpoints, Failures, Sign-Offs)"]
    VAL["Layer 4: Independent Validation Engine"] --> SRC
    VAL --> TGT
    VAL --> META
    VAL --> REP["Layer 6: Reporting & Sign-Off (JSON / HTML)"]
    PERF["Layer 5: Locust Load Tests, Benchmarks & Structured Logs"] --> API
```

## Schema Mapping (Legacy → Modern)

| Legacy (`legacy_customers`) | Modern (`modern_customers`) | Transformation |
| --- | --- | --- |
| `first_name` + `last_name` | `full_name` | Trim whitespace and concatenate |
| `email_address` | `email` | Trim and lowercase |
| `phone` | `phone` | Strip separators and spaces |
| `date_of_birth` | `birth_date` | Normalize to `YYYY-MM-DD` |
| `country_code` | `country` | Map `BD`, `UK`, `US`, `USA` and preserve full names |
| `customer_status` | `status` | Uppercase (`ACTIVE` / `INACTIVE`) |
| `total_spent` | `customer_tier` | `BRONZE` / `SILVER` / `GOLD` / `PLATINUM` |

## Project Structure

```text
data/                     Source CSV/Excel/JSON, negative fixtures, expected schema, local SQLite DBs
migrations/               Alembic schema migration scripts for legacy, modern, and metadata DBs
performance/              Locust load tests, batch benchmark runner, and benchmark results
scripts/                  Linux/macOS operational scripts (start, validate, regression, report)
src/
  api/                    FastAPI app, routes, dependencies, and Pydantic schemas
  database/               Connection manager, ORM models, source_db, target_db
  etl/                    Original file-based ETL transformations (reused across DB & file flows)
  orchestrator/           JobManager, BatchProcessor, CheckpointManager, RetryManager
  reporting/              Migration summary builder, JSON/HTML ReportGenerator, SignoffManager
  utils/                  Structured logger (logs/migratex.log) and quality summary helpers
  validators/             Schema, reconciliation, data quality, transformation, aggregate, referential integrity, and DB validator
  cli.py                  Standalone CLI runner
tests/
  unit/                   Orchestrator, mapper, CLI, and referential integrity unit tests
  integration/            DB-to-DB migration, pause/resume, retry, checkpoint, and rollback tests
  api/                    FastAPI endpoint tests via HTTPX/TestClient
  regression/             Backward compatibility tests for original ETL & negative fixtures
  performance/            10k-record throughput and memory regression checks
  aggregate/, comparison/, data_quality/, formats/, reconciliation/, schema/, transformation/
```

## Quick Start (Local Python 3.12+)

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 1. Apply Alembic schemas (defaults to local SQLite DBs under data/db/)
alembic upgrade head

# 2. Run the original file-based ETL
python run_etl.py

# 3. Run the complete test suite with coverage and HTML/Allure reports
pytest -v --cov=src --html=reports/pytest-report.html --self-contained-html

# 4. Start the FastAPI server
uvicorn src.api.main:app --reload --port 8000
```

## Running with PostgreSQL & Docker Compose

Start three isolated PostgreSQL 16 databases (`legacy_db`, `modern_db`, `metadata_db`) alongside the MigrateX FastAPI backend:

```bash
docker compose up --build
```

Environment variables supported by `DatabaseManager`:
- `MIGRATEX_LEGACY_DB_URL` (e.g. `postgresql+psycopg://migratex:migratex_password@localhost:5433/legacy_db`)
- `MIGRATEX_MODERN_DB_URL` (e.g. `postgresql+psycopg://migratex:migratex_password@localhost:5434/modern_db`)
- `MIGRATEX_METADATA_DB_URL` (e.g. `postgresql+psycopg://migratex:migratex_password@localhost:5435/metadata_db`)

## REST API Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Check connectivity for `legacy_db`, `modern_db`, `metadata_db` |
| `POST` | `/sources/seed` | Seed `legacy_db` from CSV or deterministic synthetic records |
| `POST` | `/migrations` | Create migration job and partition records into batches |
| `GET` | `/migrations` | List migration jobs (filterable by `?status=...`) |
| `GET` | `/migrations/failed` | Detect failed or orphaned migration jobs |
| `GET` | `/migrations/{job_id}` | Retrieve job details, checkpoint progress, and batch statuses |
| `POST` | `/migrations/{job_id}/start` | Start migration job (background worker by default) |
| `POST` | `/migrations/{job_id}/pause` | Pause running/created migration job cleanly |
| `POST` | `/migrations/{job_id}/resume` | Resume paused/failed job from last committed checkpoint |
| `POST` | `/migrations/{job_id}/retry` | Retry failed batches |
| `POST` | `/migrations/{job_id}/rollback` | Roll back target records created by the migration job |
| `POST` | `/migrations/{job_id}/validate` | Run independent DB-to-DB validation engine |
| `GET` | `/migrations/{job_id}/report` | Retrieve JSON or HTML (`?format=html`) migration quality report |
| `POST` | `/migrations/{job_id}/signoff` | Submit gated `APPROVED` or `REJECTED` sign-off decision |

## Measured Benchmark Results (100,000 Customer Records + 100,000 Accounts)

Measured locally via `python performance/benchmark.py --records 100000 --batch-sizes 500 1000 5000` (see `performance/results/benchmark_summary.md`):

| Batch Size | Batches | Duration (s) | Throughput (rec/s) | Avg Batch (ms) | P95 Batch (ms) | Validation |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 500 | 200 | 12.662 | 7,897.34 | 52.41 | 90.21 | PASSED |
| 1000 | 100 | 10.731 | 9,318.42 | 94.46 | 122.43 | PASSED |
| 5000 | 20 | 9.504 | 10,521.39 | 453.88 | 484.30 | PASSED |

## Operational Scripts & Linux Troubleshooting

```bash
# Seed source DB, create job, and migrate in batches
./scripts/start_migration.sh 1000 csv

# Run independent validation on MIG-001
./scripts/run_validation.sh MIG-001

# Generate JSON and HTML quality reports
./scripts/generate_report.sh MIG-001 reports

# Execute full Pytest regression + coverage suite
./scripts/run_regression.sh

# Monitor structured migration logs & inspect errors
tail -f logs/migratex.log
grep "ERROR" logs/migratex.log
```

## Pytest Markers

```bash
pytest -m unit -v
pytest -m integration -v
pytest -m api -v
pytest -m regression -v
pytest -m performance -v
pytest -m "smoke or schema or reconciliation or data_quality or transformation or aggregate" -v
```
