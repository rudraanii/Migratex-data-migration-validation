"""Integration tests for recoverable retries, checkpoint recovery, and transactional rollback."""

from __future__ import annotations

import pytest

from src.database import source_db, target_db
from src.orchestrator.job_manager import JobManager
from src.orchestrator.retry_manager import NonRecoverableMigrationError, RecoverableMigrationError
from src.validators.migration_validator import validate_database_migration


@pytest.mark.integration
def test_automatic_retry_recovers_from_transient_batch_failure(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 150, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=50, max_retries=2, backoff_seconds=0.01)

    def transient_timeout_on_batch2(_job_id: str, batch_number: int, attempt: int) -> None:
        if batch_number == 2 and attempt == 0:
            raise RecoverableMigrationError("Simulated PostgreSQL connection timeout")

    completed = manager.start_job(job.job_id, background=False, fault_injector=transient_timeout_on_batch2)
    assert completed.status == "COMPLETED"
    assert completed.completed_batches == 3
    assert completed.retry_count == 1
    assert completed.processed_records == 150
    assert completed.batches[1].retry_count == 1

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id)
    assert validation["status"] == "PASSED"


@pytest.mark.integration
def test_checkpoint_preservation_and_failed_job_recovery_after_exhausted_retries(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 200, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=50, max_retries=1, backoff_seconds=0.01)

    def persistent_outage_on_batch3(_job_id: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 3:
            raise RecoverableMigrationError("Database unreachable at 50% progress")

    failed_job = manager.start_job(job.job_id, background=False, fault_injector=persistent_outage_on_batch3)
    assert failed_job.status == "FAILED"
    assert failed_job.completed_batches == 2
    assert failed_job.failed_batches == 1
    assert failed_job.processed_records == 100
    assert failed_job.checkpoint is not None
    assert failed_job.checkpoint.last_completed_batch == 2

    # Uncommitted batch 3 must not appear in target DB
    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 100

    detected = manager.detect_failed_jobs()
    assert [j.job_id for j in detected] == [job.job_id]

    # Retry failed batches once database connectivity is restored
    recovered = manager.retry_failed_batches(job.job_id, background=False)
    assert recovered.status == "COMPLETED"
    assert recovered.completed_batches == 4
    assert recovered.failed_batches == 0
    assert recovered.processed_records == 200

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id)
    assert validation["status"] == "PASSED"


@pytest.mark.integration
def test_non_recoverable_failure_skips_retry_and_job_rollback_cleans_target(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 100, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=50, max_retries=3, backoff_seconds=0.01)

    def permanent_error_on_batch2(_job_id: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 2:
            raise NonRecoverableMigrationError("Constraint violation on batch 2")

    failed = manager.start_job(job.job_id, background=False, fault_injector=permanent_error_on_batch2)
    assert failed.status == "FAILED"
    assert failed.retry_count == 0
    assert failed.completed_batches == 1

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 50

    rollback_summary = manager.rollback_job(job.job_id)
    assert rollback_summary["status"] == "ROLLED_BACK"
    assert rollback_summary["deleted_customers"] == 50
    assert rollback_summary["deleted_accounts"] == 50

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 0
        assert target_db.count_accounts(tgt) == 0

    rolled_back_job = manager.get_job(job.job_id)
    assert rolled_back_job.status == "ROLLED_BACK"
    assert rolled_back_job.processed_records == 0
