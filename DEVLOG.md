# MigrateX Development Log (`DEVLOG.md`)

A chronological log of key architectural decisions, bugs uncovered, and performance optimizations implemented while evolving the baseline file-based ETL framework into **MigrateX**.

---

## Decision 1 — Separation of Migration Engine and Validation Engine
- **Context**: A migration system should not validate itself solely via insertion return codes.
- **Decision**: Kept `src/orchestrator/` + `src/database/target_db.py` completely separate from `src/validators/migration_validator.py`. The validation engine independently queries `legacy_db` and `modern_db`, reuses all original DataFrame validators (`schema_validator`, `reconciliation_validator`, `data_quality_validator`, `transformation_validator`, `aggregate_validator`), and adds `referential_integrity.py` for `customer_accounts`.
- **Benefit**: Independent verification catches missing rows, extra rows, orphaned child accounts, and transformation drift even if an external process modifies target tables.

## Decision 2 — Dual-Backend SQLAlchemy Architecture (PostgreSQL + SQLite)
- **Context**: Target production/Docker environments run three separate PostgreSQL instances (`legacy_db`, `modern_db`, `metadata_db`), while local developer workflows and GitHub Actions unit/integration runs benefit from zero-daemon isolation.
- **Decision**: Built `DatabaseManager` in `src/database/connection.py` with three independent `DeclarativeBase` registries (`LegacyBase`, `ModernBase`, `MetadataBase`) and Alembic multi-target support (`migrations/env.py`) using separate version tables (`alembic_version_legacy`, `alembic_version_modern`, `alembic_version_metadata`). Defaults to isolated SQLite WAL files in `data/db/` when PostgreSQL environment variables are absent.

## Decision 3 — Atomic Batching, Checkpoints, Retries & Rollback Distinction
- **Decision**:
  - **Retry vs. Rollback**: `BatchProcessor` wraps target writes in a database transaction (`modern_session`). On any batch error, uncommitted target changes are rolled back immediately (`tgt_sess.rollback()`). `RetryManager` classifies transient recoverable exceptions (`RecoverableMigrationError`, `TimeoutError`, `OperationalError` lock/timeout) vs. permanent errors (`NonRecoverableMigrationError`, `IntegrityError`, `ValueError`), retrying only recoverable failures with exponential backoff while leaving previously committed checkpoints intact.
  - **Pause & Resume**: `JobManager.pause_job()` sets `pause_requested=True` and signals the worker thread event; the active worker finishes its current atomic batch, saves the checkpoint (`last_completed_batch`, `last_customer_id`), and transitions cleanly to `PAUSED`. Resuming skips completed batches and uses idempotent `ON CONFLICT DO UPDATE` upserts so restarts never duplicate rows.
  - **Job-level Rollback**: `rollback_job()` deletes target records tagged with `migrated_job_id` in foreign-key-safe order (`modern_accounts` then `modern_customers`).

## Bug & Performance Resolutions

### 1. CI Pipeline Error Suppression (`|| true`)
- **Finding**: `.github/workflows/etl-validation-tests.yml` appended `|| true` to both `python run_etl.py` and `pytest`, allowing broken builds to appear green.
- **Resolution**: Removed `|| true` and expanded CI to run Alembic schema migrations, full Pytest + coverage, CLI end-to-end validation checks, and Docker image builds.

### 2. CSV Phone Number Integer Inference (`src/readers/csv_reader.py`)
- **Finding**: When testing `data_quality_summary(source_csv_df, target_csv_df)` in regression tests, `transformation_mismatches` flagged all 25 rows on `phone`. `pd.read_csv()` had inferred target numeric phone strings (e.g., `+8801712345678`, `01713456789`) as `int64`, stripping leading `+` and `0`.
- **Resolution**: Added `dtype={"phone": str}` in `read_csv()`, aligning CSV reads with `data/expected/expected_schema.json` (`"phone": "string"`).

### 3. SQLAlchemy `DetachedInstanceError` on API Serialization
- **Finding**: `POST /migrations` failed Pydantic serialization on `job.checkpoint` after `JobManager.create_job()` closed its metadata session.
- **Resolution**: Updated `create_job()` to return `self.get_job(job_id)`, ensuring relationships (`checkpoint`, `batches`) are eagerly loaded prior to session expunge.

### 4. >200x Throughput Optimization for 100,000-Record Batches
- **Finding**: Initial 10,000-record batched benchmark ran at only `~47 rec/s` (~20s per 1,000-row batch) due to:
  1. Calling `pd.to_datetime()` twice per row inside the transformation loop (~10ms per scalar call).
  2. Multi-row `.values(chunk)` compiling huge 6,500-parameter SQL statements on every batch.
  3. Fetching accounts with chunked `IN (...)` lists and aggregating batch totals in Python.
- **Resolution**:
  1. Added stdlib `date.fromisoformat()` / `strptime` fast-path in `_normalize_date_str()` (falling back to `pd.to_datetime` only for non-standard formats).
  2. Switched `upsert_customers_batch`, `upsert_accounts_batch`, and `upsert_legacy_customers` to SQLAlchemy `executemany` (`session.execute(upsert_stmt, chunk)`), compiling one SQL template per batch and avoiding SQLite bind-parameter limits.
  3. Added single-query indexed range scan `fetch_accounts_by_customer_range()` and SQL `func.count()` / `func.sum()` batch counters.
- **Result**: 100,000 customer records (+ 100,000 linked accounts) migrated and independently validated in **9.50s–12.66s** (`7,897`–`10,521 rec/s`).
