"""Atomic batch extraction, transformation, idempotent loading, and transaction rollback."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import time
from typing import Any, Callable

from sqlalchemy import func

from src.database import source_db, target_db
from src.database.connection import DatabaseManager
from src.database.models import (
    LegacyCustomer,
    MigrationBatch,
    MigrationFailedRecord,
    MigrationJob,
)
from src.orchestrator.checkpoint_manager import CheckpointManager
from src.orchestrator.retry_manager import RetryManager, is_recoverable_error
from src.utils.logger import get_logger, log_migration_event

FaultInjector = Callable[[str, int, int], None]


@dataclass(frozen=True)
class BatchExecutionResult:
    """Outcome summary for a single batch execution."""

    batch_number: int
    status: str
    processed_count: int
    retry_count: int
    duration_ms: float
    error_message: str | None = None


def _serialize_legacy_customer(customer: LegacyCustomer) -> dict[str, Any]:
    return {
        "customer_id": int(customer.customer_id),
        "first_name": customer.first_name,
        "last_name": customer.last_name,
        "email_address": customer.email_address,
        "phone": customer.phone,
        "date_of_birth": customer.date_of_birth,
        "country_code": customer.country_code,
        "customer_status": customer.customer_status,
        "registration_date": customer.registration_date,
        "total_orders": int(customer.total_orders),
        "total_spent": float(customer.total_spent),
    }


def _unresolved_failed_count(meta_session, job_id: str) -> int:
    count = (
        meta_session.query(func.count(MigrationFailedRecord.id))
        .filter_by(job_id=job_id, resolved=False)
        .scalar()
    )
    return int(count or 0)


class BatchProcessor:
    """Executes individual migration batches with transactional rollback and retry support."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        retry_manager: RetryManager | None = None,
        checkpoint_manager: CheckpointManager | None = None,
    ) -> None:
        self.db_manager = db_manager
        self.retry_manager = retry_manager or RetryManager()
        self.checkpoint_manager = checkpoint_manager or CheckpointManager()
        self.logger = get_logger(__name__)

    def diagnose_batch_failure(
        self,
        job_id: str,
        start_customer_id: int,
        end_customer_id: int,
    ) -> list[dict[str, Any]]:
        """Re-run each record in a rollback-only transaction with savepoints to pinpoint bad records."""
        with self.db_manager.legacy_session() as src_sess:
            legacy_customers = source_db.fetch_customer_batch(
                src_sess, start_customer_id, end_customer_id
            )
            legacy_accounts = source_db.fetch_accounts_by_customer_range(
                src_sess, start_customer_id, end_customer_id
            )

        accounts_by_cid: dict[int, list] = defaultdict(list)
        for account in legacy_accounts:
            accounts_by_cid[int(account.customer_id)].append(account)

        bad_records: list[dict[str, Any]] = []
        with self.db_manager.modern_session() as tgt_sess:
            tgt_sess.begin()
            try:
                for customer in legacy_customers:
                    try:
                        with tgt_sess.begin_nested():
                            modern_cust = target_db.transform_legacy_customer_to_modern(
                                customer, job_id=job_id
                            )
                            modern_accts = [
                                target_db.transform_legacy_account_to_modern(acct, job_id=job_id)
                                for acct in accounts_by_cid.get(int(customer.customer_id), [])
                            ]
                            target_db.upsert_customers_batch(tgt_sess, [modern_cust], commit=False)
                            target_db.upsert_accounts_batch(tgt_sess, modern_accts, commit=False)
                            tgt_sess.flush()
                    except Exception as rec_exc:
                        bad_records.append(
                            {
                                "customer_id": int(customer.customer_id),
                                "payload_json": json.dumps(_serialize_legacy_customer(customer)),
                                "error_type": type(rec_exc).__name__,
                                "error_message": str(rec_exc),
                            }
                        )
            finally:
                tgt_sess.rollback()

        return bad_records

    def process_batch(
        self,
        job_id: str,
        batch_number: int,
        *,
        max_retries: int = 3,
        backoff_seconds: float | None = None,
        fault_injector: FaultInjector | None = None,
    ) -> BatchExecutionResult:
        """Process a single batch atomically with rollback on error and bounded retries."""
        with self.db_manager.metadata_session() as meta:
            batch = (
                meta.query(MigrationBatch)
                .filter_by(job_id=job_id, batch_number=batch_number)
                .one()
            )
            job = meta.get(MigrationJob, job_id)
            assert job is not None, f"Missing job {job_id}"
            start_customer_id = batch.start_customer_id
            end_customer_id = batch.end_customer_id
            batch.status = "RUNNING"
            batch.error_type = None
            batch.error_message = None
            batch.started_at = datetime.now(timezone.utc)
            meta.commit()

        log_migration_event(
            self.logger,
            logging.INFO,
            "batch_start",
            f"Processing batch {batch_number:03d} ({start_customer_id}-{end_customer_id})",
            job_id=job_id,
            batch_id=batch_number,
        )

        started_perf = time.perf_counter()
        attempt = 0

        while True:
            try:
                if fault_injector is not None:
                    fault_injector(job_id, batch_number, attempt)

                with self.db_manager.legacy_session() as src_sess:
                    legacy_customers = source_db.fetch_customer_batch(
                        src_sess, start_customer_id, end_customer_id
                    )
                    legacy_accounts = source_db.fetch_accounts_by_customer_range(
                        src_sess, start_customer_id, end_customer_id
                    )

                modern_customers = [
                    target_db.transform_legacy_customer_to_modern(c, job_id=job_id)
                    for c in legacy_customers
                ]
                modern_accounts = [
                    target_db.transform_legacy_account_to_modern(a, job_id=job_id)
                    for a in legacy_accounts
                ]

                customer_ids = [c["customer_id"] for c in modern_customers]
                account_ids = [a["account_id"] for a in modern_accounts]

                with self.db_manager.modern_session() as tgt_sess:
                    try:
                        with self.db_manager.metadata_session() as meta_snap:
                            target_db.snapshot_existing_target_rows(
                                tgt_sess, meta_snap, job_id, customer_ids, account_ids
                            )
                        target_db.upsert_customers_batch(tgt_sess, modern_customers, commit=False)
                        target_db.upsert_accounts_batch(tgt_sess, modern_accounts, commit=False)
                        tgt_sess.commit()
                    except Exception:
                        tgt_sess.rollback()
                        raise

                duration_ms = round((time.perf_counter() - started_perf) * 1000.0, 2)
                processed = len(modern_customers)

                with self.db_manager.metadata_session() as meta:
                    batch = (
                        meta.query(MigrationBatch)
                        .filter_by(job_id=job_id, batch_number=batch_number)
                        .one()
                    )
                    job = meta.get(MigrationJob, job_id)
                    assert job is not None

                    batch.status = "COMPLETED"
                    batch.processed_count = processed
                    batch.duration_ms = duration_ms
                    batch.completed_at = datetime.now(timezone.utc)

                    self.checkpoint_manager.save_checkpoint(
                        meta,
                        job_id,
                        batch_number=batch_number,
                        last_customer_id=end_customer_id,
                        committed_delta=processed,
                    )

                    # Mark previously logged failed records for this batch as resolved on success
                    meta.query(MigrationFailedRecord).filter_by(
                        job_id=job_id, batch_number=batch_number, resolved=False
                    ).update({"resolved": True})
                    meta.flush()

                    completed_batches, processed_total = (
                        meta.query(
                            func.count(MigrationBatch.id),
                            func.coalesce(func.sum(MigrationBatch.processed_count), 0),
                        )
                        .filter_by(job_id=job_id, status="COMPLETED")
                        .one()
                    )
                    failed_batches = (
                        meta.query(func.count(MigrationBatch.id))
                        .filter_by(job_id=job_id, status="FAILED")
                        .scalar()
                    )

                    job.completed_batches = int(completed_batches or 0)
                    job.failed_batches = int(failed_batches or 0)
                    job.processed_records = int(processed_total or 0)
                    job.failed_records_count = _unresolved_failed_count(meta, job_id)
                    job.updated_at = datetime.now(timezone.utc)
                    meta.commit()

                log_migration_event(
                    self.logger,
                    logging.INFO,
                    "batch_complete",
                    f"Batch {batch_number:03d} completed ({processed} records in {duration_ms} ms)",
                    job_id=job_id,
                    batch_id=batch_number,
                    retry_count=attempt,
                )
                return BatchExecutionResult(
                    batch_number=batch_number,
                    status="COMPLETED",
                    processed_count=processed,
                    retry_count=attempt,
                    duration_ms=duration_ms,
                )

            except Exception as exc:
                recoverable = is_recoverable_error(exc)

                if self.retry_manager.can_retry(attempt, exc, max_retries=max_retries):
                    attempt += 1
                    with self.db_manager.metadata_session() as meta:
                        batch = (
                            meta.query(MigrationBatch)
                            .filter_by(job_id=job_id, batch_number=batch_number)
                            .one()
                        )
                        job = meta.get(MigrationJob, job_id)
                        batch.retry_count += 1
                        if job is not None:
                            job.retry_count += 1
                        meta.commit()

                    log_migration_event(
                        self.logger,
                        logging.WARNING,
                        "batch_retry",
                        f"Retrying batch {batch_number:03d} (attempt {attempt}/{max_retries})",
                        job_id=job_id,
                        batch_id=batch_number,
                        retry_count=attempt,
                        error_details=str(exc),
                    )
                    self.retry_manager.wait_before_retry(attempt - 1, base_delay=backoff_seconds)
                    continue

                # Exhausted retries or non-recoverable failure -> pinpoint bad records while keeping batch rolled back
                duration_ms = round((time.perf_counter() - started_perf) * 1000.0, 2)
                error_type = type(exc).__name__
                error_msg = str(exc)

                diagnosed_records: list[dict[str, Any]] = []
                if not recoverable:
                    try:
                        diagnosed_records = self.diagnose_batch_failure(
                            job_id, start_customer_id, end_customer_id
                        )
                    except Exception:
                        diagnosed_records = []

                with self.db_manager.metadata_session() as meta:
                    batch = (
                        meta.query(MigrationBatch)
                        .filter_by(job_id=job_id, batch_number=batch_number)
                        .one()
                    )
                    job = meta.get(MigrationJob, job_id)
                    assert job is not None

                    batch.status = "FAILED"
                    batch.duration_ms = duration_ms
                    batch.error_type = error_type
                    batch.error_message = error_msg
                    batch.completed_at = datetime.now(timezone.utc)

                    if diagnosed_records:
                        for bad in diagnosed_records:
                            meta.add(
                                MigrationFailedRecord(
                                    job_id=job_id,
                                    batch_number=batch_number,
                                    customer_id=bad["customer_id"],
                                    payload_json=bad["payload_json"],
                                    error_type=bad["error_type"],
                                    error_message=bad["error_message"],
                                    recoverable=recoverable,
                                    resolved=False,
                                )
                            )
                    else:
                        meta.add(
                            MigrationFailedRecord(
                                job_id=job_id,
                                batch_number=batch_number,
                                customer_id=start_customer_id,
                                payload_json=json.dumps(
                                    {
                                        "start_customer_id": start_customer_id,
                                        "end_customer_id": end_customer_id,
                                        "record_count": batch.record_count,
                                    }
                                ),
                                error_type=error_type,
                                error_message=error_msg,
                                recoverable=recoverable,
                                resolved=False,
                            )
                        )
                    meta.flush()

                    job.failed_batches = (
                        meta.query(func.count(MigrationBatch.id))
                        .filter_by(job_id=job_id, status="FAILED")
                        .scalar()
                        or 0
                    )
                    job.failed_records_count = _unresolved_failed_count(meta, job_id)
                    job.error_message = f"Batch {batch_number:03d} failed ({error_type}): {error_msg}"
                    job.updated_at = datetime.now(timezone.utc)
                    meta.commit()

                if diagnosed_records:
                    for bad in diagnosed_records:
                        log_migration_event(
                            self.logger,
                            logging.ERROR,
                            "record_failed",
                            (
                                f"Record failure in batch {batch_number:03d}: "
                                f"customer_id={bad['customer_id']} reason={bad['error_message']}"
                            ),
                            job_id=job_id,
                            batch_id=batch_number,
                            retry_count=attempt,
                            error_details=f"{bad['error_type']}: {bad['error_message']}",
                        )

                log_migration_event(
                    self.logger,
                    logging.ERROR,
                    "batch_failed",
                    f"Batch {batch_number:03d} failed permanently after {attempt} retries",
                    job_id=job_id,
                    batch_id=batch_number,
                    retry_count=attempt,
                    error_details=f"{error_type}: {error_msg}",
                )
                return BatchExecutionResult(
                    batch_number=batch_number,
                    status="FAILED",
                    processed_count=0,
                    retry_count=attempt,
                    duration_ms=duration_ms,
                    error_message=f"{error_type}: {error_msg}",
                )
