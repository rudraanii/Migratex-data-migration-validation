"""Integration tests for batch partitioning, background pause/resume, and idempotency."""

from __future__ import annotations

import threading

import pytest

from src.database import source_db, target_db
from src.orchestrator.job_manager import JobManager
from src.validators.migration_validator import validate_database_migration


@pytest.mark.integration
def test_batch_migration_pause_and_resume_preserves_idempotency(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 2500, start_id=1001, generate_accounts=True)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=500)
    assert job.total_records == 2500
    assert job.total_batches == 5

    batch1_entered = threading.Event()
    pause_issued = threading.Event()

    def pause_during_batch1(_job_id: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 1:
            batch1_entered.set()
            pause_issued.wait(timeout=5.0)

    manager.start_job(job.job_id, background=True, fault_injector=pause_during_batch1)
    assert batch1_entered.wait(timeout=5.0)

    # Request pause while batch 1 is in progress; worker finishes batch 1 and pauses before batch 2
    manager.pause_job(job.job_id, wait=False)
    pause_issued.set()

    paused_job = manager.wait_for_job(job.job_id, timeout=10.0)
    assert paused_job.status == "PAUSED"
    assert paused_job.completed_batches == 1
    assert paused_job.processed_records == 500
    assert paused_job.checkpoint is not None
    assert paused_job.checkpoint.last_completed_batch == 1

    # Resume and finish remaining batches 2..5 without duplicating batch 1
    resumed = manager.resume_job(job.job_id, background=False)
    assert resumed.status == "COMPLETED"
    assert resumed.completed_batches == 5
    assert resumed.processed_records == 2500

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 2500
        assert target_db.count_accounts(tgt) == 2500

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id)
    assert validation["status"] == "PASSED"
    assert validation["duplicate_count"] == 0
    assert validation["missing_count"] == 0
