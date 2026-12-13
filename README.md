# MigrateX — Automated Database Migration & Validation System

[![MigrateX CI](https://github.com/rudraanii/migratex-data-migration-validation/actions/workflows/etl-validation-tests.yml/badge.svg)](https://github.com/rudraanii/migratex-data-migration-validation/actions/workflows/etl-validation-tests.yml)

## Overview

**MigrateX** is a local automated database migration, orchestration, validation, reporting, and load-testing platform built on Python 3.12, FastAPI, SQLAlchemy, Alembic, SQLite, Pytest, and Locust.

> Note: All local tests, CLI migrations, API smoke checks, and benchmarks are verified on **SQLite**. PostgreSQL connection/Docker support exists in code ([connection.py](src/database/connection.py), [docker-compose.yml](docker-compose.yml)) but is **not verified** in a live PostgreSQL or Docker runtime in this environment.

It evolves the original file-based CSV/Excel/JSON ETL validation framework into a full migration management system while keeping backward compatibility with the existing file-based ETL pipeline and test suite.

## Core Features

- **Database-to-Database Migration**: Extracts customer and account records from `legacy_db` (`legacy_customers`, `legacy_accounts`), applies schema mapping and standardization (`first_name` + `last_name` → `full_name`, `email_address` → `email`, `country_code` → `country`, `customer_status` → `status`, `total_spent` → `customer_tier`), and upserts idempotently into `modern_db` (`modern_customers`, `modern_accounts`).
- **Job Orchestration & Concurrency Safety**: Create migration jobs (`MIG-001`), start background workers via atomic DB status claiming (`UPDATE ... WHERE status IN ('CREATED','PAUSED','FAILED')`), pause cleanly at batch boundaries, resume from committed checkpoints, detect failed/stale jobs, and block duplicate job starts or rollbacks while a worker thread is still alive.
- **Snapshot-Safe Rollback**: Captures pre-existing target rows once per job into `migration_target_snapshots` before batch upserts so rolling back restores pre-existing target records rather than deleting them, while removing newly created job rows idempotently.
- **Recoverable Auto-Retry & Per-Record Failure Diagnosis**: Retries transient recoverable errors (`RecoverableMigrationError`, timeouts, lock errors) with exponential backoff, rolls back failed batch transactions immediately, and pinpoints exact failing records (`diagnose_batch_failure` via savepoint rollback-only execution) into `migration_failed_records`.
- **Independent Validation & Checksum Proof**: Independently queries `legacy_db` and `modern_db` to verify schema compliance, customer & account reconciliation (missing/extra `customer_id` and `account_id`), duplicates, data quality, transformations, aggregates, referential integrity, and **SHA256 row & sorted dataset checksums** (`source_digest` vs. `target_digest`).
- **Reporting & Simulated Sign-Off**: Generates JSON and HTML proof reports (rows moved, missing/extra IDs, duplicates, SHA256 digests, final `PASS`/`FAIL` verdict) and gates simulated sign-off approval on passing validation checks.
- **Single-Page Control Dashboard**: Serves a lightweight plain HTML + vanilla JavaScript dashboard (`GET /`) directly from FastAPI displaying the jobs table, `Start` / `Rollback` / `Validate` actions, quick CSV demo seeding/creation, and the report summary with SHA256 checksum results.

## Architecture

```mermaid
flowchart TD
    API["Layer 1: FastAPI Control API & CLI"] --> ORCH["Layer 2: Orchestrator (JobManager, BatchProcessor, CheckpointManager, RetryManager)"]
    ORCH --> SRC["Layer 3A: Legacy Source DB (legacy_db / CSV)"]
    ORCH --> TGT["Layer 3B: Modern Target DB (modern_db)"]
    ORCH --> META["Metadata Store (Jobs, Batches, Checkpoints, Snapshots, Failures, Sign-Offs)"]
    VAL["Layer 4: Independent Validation Engine (Schema, Recon, Quality, Ref Integrity, SHA256 Checksums)"] --> SRC
    VAL --> TGT
    VAL --> META
    VAL --> REP["Layer 6: Reporting & Simulated Sign-Off (JSON / HTML)"]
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
postman/                  Postman v2.1 API collection (migratex.postman_collection.json)
scripts/                  Linux/macOS operational & API curl smoke scripts
src/
  api/                    FastAPI app, single-page dashboard UI, routes, dependencies, and Pydantic schemas
  database/               Connection manager, ORM models, source_db, target_db
  etl/                    Original file-based ETL transformations (reused across DB & file flows)
  orchestrator/           JobManager, BatchProcessor, CheckpointManager, RetryManager
  reporting/              Migration summary builder, JSON/HTML ReportGenerator, SignoffManager
  utils/                  Structured logger (logs/migratex.log) and quality summary helpers
  validators/             Schema, reconciliation, data quality, transformation, aggregate, referential integrity, checksum, and DB validator
  cli.py                  Standalone CLI runner
tests/
  unit/                   Orchestrator, mapper, checksum, CLI, and referential integrity unit tests
  integration/            DB-to-DB migration, pause/resume, retry, transaction/job rollback, and failure validation tests
  api/                    FastAPI endpoint tests via HTTPX/TestClient
  regression/             Backward compatibility tests for original ETL & negative fixtures
  performance/            10k-record throughput and memory regression checks
  aggregate/, comparison/, data_quality/, formats/, reconciliation/, schema/, transformation/
```

## Quick Start (Local Python 3.12+ / SQLite)

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 1. Apply Alembic schemas (creates local SQLite DBs under data/db/)
alembic upgrade head

# 2. Run the original file-based ETL
python run_etl.py

# 3. Run the complete test suite with coverage and HTML/Allure reports
./scripts/run_regression.sh

# 4. Run end-to-end curl API checks against an ephemeral FastAPI server
./scripts/test_api.sh

# 5. Start the FastAPI server and open http://127.0.0.1:8000/ for the dashboard
uvicorn src.api.main:app --reload --port 8000
```

## Test Suite & Coverage

Verified locally via `pytest --cov=src --cov-report=term-missing` on SQLite:

- **66 passed** (`64` core/ETL/orchestration/validation/API/performance tests + `2` dashboard API tests)
- **92% statement coverage** (`2,037` statements, `156` missed across `src/`)

## REST API Endpoints & Postman

Import [postman/migratex.postman_collection.json](postman/migratex.postman_collection.json) into Postman or run `./scripts/test_api.sh`:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/` | Single-page HTML/JS control dashboard (jobs table, Start/Rollback/Validate, report & SHA256 checksum summary) |
| `GET` | `/health` | Check connectivity for `legacy_db`, `modern_db`, `metadata_db` |
| `POST` | `/sources/seed` | Seed `legacy_db` from CSV or deterministic synthetic records |
| `POST` | `/migrations` | Create migration job and partition records into batches |
| `GET` | `/migrations` | List migration jobs (filterable by `?status=...`) |
| `GET` | `/migrations/failed` | Detect failed or stale `RUNNING` migration jobs |
| `GET` | `/migrations/{job_id}` | Retrieve job details, checkpoint progress, and batch statuses |
| `POST` | `/migrations/{job_id}/start` | Start migration job (background worker by default) |
| `POST` | `/migrations/{job_id}/pause` | Pause running/created migration job cleanly |
| `POST` | `/migrations/{job_id}/resume` | Resume paused/failed job from last committed checkpoint |
| `POST` | `/migrations/{job_id}/retry` | Retry failed batches |
| `POST` | `/migrations/{job_id}/rollback` | Restore pre-existing rows & delete job-created rows (`409` if worker alive) |
| `POST` | `/migrations/{job_id}/validate` | Run independent DB-to-DB validation & SHA256 checksum engine |
| `GET` | `/migrations/{job_id}/report` | Retrieve JSON or HTML (`?format=html`) proof report |
| `POST` | `/migrations/{job_id}/signoff` | Submit gated simulated sign-off (`APPROVED` / `REJECTED`) |

## Measured Benchmark Results (100,000 Customer Records + 100,000 Accounts on SQLite)

Measured locally via `python performance/benchmark.py --records 100000 --batch-sizes 500 1000 5000` (see [performance/results/benchmark_summary.md](performance/results/benchmark_summary.md)):

| Batch Size | Batches | Duration (s) | Throughput (rec/s) | Avg Batch (ms) | P95 Batch (ms) | Validation |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 500 | 200 | 12.662 | 7,897.34 | 52.41 | 90.21 | PASSED |
| 1000 | 100 | 10.731 | 9,318.42 | 94.46 | 122.43 | PASSED |
| 5000 | 20 | 9.504 | 10,521.39 | 453.88 | 484.30 | PASSED |

## Operational Scripts & Linux Troubleshooting

```bash
./scripts/start_migration.sh 1000 csv
./scripts/run_validation.sh MIG-001
./scripts/generate_report.sh MIG-001 reports
./scripts/run_regression.sh
./scripts/test_api.sh

# Monitor structured migration logs & inspect errors
tail -f logs/migratex.log
grep "ERROR" logs/migratex.log
```

## Deploy on Render

MigrateX includes [render.yaml](render.yaml), [.python-version](.python-version), and a hardened [Dockerfile](Dockerfile) for one-click deployment on Render:

1. Push/connect the GitHub repository (`https://github.com/rudraanii/Migratex-data-migration-validation`) in the Render Dashboard (**New → Blueprint**).
2. Render reads [render.yaml](render.yaml), builds the Docker web service (`healthCheckPath: /health`), provisions a managed PostgreSQL database (`migratex-db`), injects `DATABASE_URL`, runs `alembic upgrade head`, and starts `uvicorn` on `$PORT` (`--workers 1`).
3. Alternatively, create a standalone **Web Service** (`Docker` or `Python 3.12`) without a database for an ephemeral SQLite demo, or attach any `DATABASE_URL` (`postgres://` / `postgresql://` URLs normalize automatically to `postgresql+psycopg://`).
4. Optional security: set `MIGRATEX_API_KEY` in Render Environment settings to protect write/execution routes (`POST /sources/seed`, `POST /migrations*`, `GET /migrations/failed`, and `?save=true` report writes) while keeping the dashboard and read-only job/report views publicly accessible (use the dashboard's **API Key** button or `X-API-Key` / `Authorization: Bearer` headers for write actions).

> Render Free-tier notes: Free web services spin down after 15 minutes of inactivity and use an ephemeral disk (SQLite data resets on restart/redeploy unless connected to PostgreSQL); Free PostgreSQL instances expire per Render's free-tier policy.

## Packaging Without Virtual Environment

Do not zip `venv/`. Create a clean source archive from Git so executable script permissions (`scripts/*.sh`) are preserved:

```bash
git archive --format=zip --output=migratex.zip HEAD
```

## Limitations

- **Local demo & unverified live PostgreSQL/Docker runtime**: Verified locally and in CI on SQLite. PostgreSQL driver normalization, Alembic schemas, [Dockerfile](Dockerfile), [docker-compose.yml](docker-compose.yml), and [render.yaml](render.yaml) are configured in code, but have not been exercised against a live Docker or PostgreSQL daemon in this local environment.
- **Optional API-key auth & simulated sign-off**: Authentication is disabled by default unless `MIGRATEX_API_KEY` is configured, and sign-off records free-form reviewer names gated on local validation checks.
- **Single-host worker model**: Background migration execution uses in-process Python threads, so web deployments must run single-process (`--workers 1` / 1 instance).
- **Clean sample & synthetic dataset**: Validated against a 25-row sample CSV and deterministic Faker-generated records rather than messy, unnormalized production data.
