# MigrateX Development Log (`DEVLOG.md`)

A chronological log of key architectural decisions, bugs uncovered, and performance optimizations implemented while evolving the baseline file-based ETL framework into **MigrateX**.

---

## Decision 1 — Separation of Migration Engine and Validation Engine
- **Context**: A migration system should not validate itself solely via insertion return codes.
- **Decision**: Kept `src/orchestrator/` + `src/database/target_db.py` completely separate from `src/validators/migration_validator.py`. The validation engine independently queries `legacy_db` and `modern_db`, reuses all original DataFrame validators (`schema_validator`, `reconciliation_validator`, `data_quality_validator`, `transformation_validator`, `aggregate_validator`), adds `referential_integrity.py` for `customer_accounts`, and adds `checksum_validator.py` for SHA256 row and dataset verification.
- **Benefit**: Independent verification catches missing rows, extra rows, orphaned child accounts, transformation drift, and subtle field mutations even if an external process modifies target tables.

## Decision 2 — SQLite Local Execution with PostgreSQL Code Compatibility
- **Context**: Local execution, Pytest runs, and CI rely on zero-daemon SQLite databases under `data/db/`, while SQLAlchemy + Alembic configurations remain compatible with PostgreSQL connection strings.
- **Decision**: Built `DatabaseManager` in `src/database/connection.py` with three independent `DeclarativeBase` registries (`LegacyBase`, `ModernBase`, `MetadataBase`) and Alembic multi-target support (`migrations/env.py`) using separate version tables (`alembic_version_legacy`, `alembic_version_modern`, `alembic_version_metadata`). Defaults to isolated SQLite WAL files in `data/db/` when environment variables are absent.

## Decision 3 — Atomic Batching, Checkpoints, Snapshot Rollback & Concurrency Controls
- **Decision**:
  - **Retry vs. Rollback**: `BatchProcessor` wraps target writes in a database transaction (`modern_session`). On any batch error, uncommitted target changes are rolled back immediately (`tgt_sess.rollback()`). `RetryManager` classifies transient recoverable exceptions (`RecoverableMigrationError`, `TimeoutError`, `OperationalError` lock/timeout) vs. permanent errors (`NonRecoverableMigrationError`, `IntegrityError`, `ValueError`).
  - **Snapshot-Safe Job Rollback**: Before upserting each batch, `snapshot_existing_target_rows()` captures pre-existing rows once per job into `migration_target_snapshots` (`old_row_json`). `rollback_job()` deletes only newly created rows without snapshots and restores snapshotted rows to their original values idempotently.
  - **Concurrency Safety**: `rollback_job()` joins the worker thread (timeout 10s) and raises `ValueError` (`409 Conflict` in FastAPI) if the worker is still alive. `_launch_worker()` claims the job atomically via `UPDATE migration_jobs SET status='RUNNING' WHERE job_id=:id AND status IN ('CREATED','PAUSED','FAILED')` inside `self._lock`.

## Decision 4 — Checksum Validation Design (`src/validators/checksum_validator.py`)
- **Decision**: Rather than hashing raw legacy strings (which differ in whitespace, casing, phone formatting, date layout, and derived `customer_tier`), `checksum_validator.py` generates expected target rows via `transform_legacy_customer_to_modern` and `transform_legacy_account_to_modern`, formats floats to 2 decimal places, excludes `migrated_job_id` and `updated_at`, and compares SHA256 row digests plus sorted dataset digests (`source_digest` vs. `target_digest`).

## Bug & Performance Resolutions

### 1. CI Pipeline Error Suppression (`|| true`)
- **Finding**: `.github/workflows/etl-validation-tests.yml` appended `|| true` to both `python run_etl.py` and `pytest`, allowing broken builds to appear green.
- **Resolution**: Removed `|| true` and updated CI to run Alembic schema migrations, full Pytest + coverage, `scripts/test_api.sh`, and CLI end-to-end validation checks on SQLite.

### 2. CSV Phone Number Integer Inference (`src/readers/csv_reader.py`)
- **Finding**: When testing `data_quality_summary(source_csv_df, target_csv_df)` in regression tests, `transformation_mismatches` flagged all 25 rows on `phone`. `pd.read_csv()` had inferred target numeric phone strings (e.g., `+8801712345678`, `01713456789`) as `int64`, stripping leading `+` and `0`.
- **Resolution**: Added `dtype={"phone": str}` in `read_csv()`, aligning CSV reads with `data/expected/expected_schema.json` (`"phone": "string"`).

### 3. SQLAlchemy `DetachedInstanceError` on API Serialization
- **Finding**: `POST /migrations` failed Pydantic serialization on `job.checkpoint` after `JobManager.create_job()` closed its metadata session.
- **Resolution**: Updated `create_job()` to return `self.get_job(job_id)`, ensuring relationships (`checkpoint`, `batches`) are eagerly loaded prior to session expunge.

### 4. >200x Throughput Optimization for 100,000-Record Batches
- **Finding**: Initial 10,000-record batched benchmark ran at only `~47 rec/s` (~20s per 1,000-row batch) due to per-row `pd.to_datetime()` calls, multi-row `.values(chunk)` query compilation overhead, and Python-side batch aggregation.
- **Resolution**: Switched `_normalize_date_str()` to a stdlib `date.fromisoformat()` / `strptime` fast-path, moved bulk upserts to SQLAlchemy `executemany` (`session.execute(upsert_stmt, chunk)`), and switched account/counter queries to single range scans and SQL `func.count()` / `func.sum()`.
- **Result**: 100,000 customer records (+ 100,000 linked accounts) migrated and independently validated in **9.50s–12.66s** (`7,897`–`10,521 rec/s`).

### 5. SQLite Implicit `SAVEPOINT` Auto-Commit Bug in `diagnose_batch_failure`
- **Finding**: During `diagnose_batch_failure()`, calling `tgt_sess.begin_nested()` without an explicit outer `BEGIN` caused `sqlite3` to treat `SAVEPOINT` as a top-level transaction, committing rows on `RELEASE SAVEPOINT` instead of rolling back on `tgt_sess.rollback()`.
- **Resolution**: Configured `dbapi_connection.isolation_level = None` and `@event.listens_for(engine, "begin")` emitting `BEGIN` in `src/database/connection.py`, plus explicit `tgt_sess.begin()` before the per-record savepoint loop in `diagnose_batch_failure()`. Confirmed zero partial writes remain after non-recoverable batch failures.
