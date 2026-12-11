"""Automated performance test verifying batched throughput on 10,000+ records."""

from __future__ import annotations

import time
import tracemalloc

import pytest

from src.database import source_db, target_db
from src.orchestrator.job_manager import JobManager
from src.validators.migration_validator import validate_database_migration


@pytest.mark.performance
def test_10k_record_batched_migration_throughput_and_validation(isolated_db_manager):
    record_count = 10_000
    with isolated_db_manager.legacy_session() as src:
        inserted = source_db.seed_synthetic_customers(src, record_count, start_id=1, generate_accounts=True)
        assert inserted == record_count

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=1000)
    assert job.total_batches == 10

    tracemalloc.start()
    started = time.perf_counter()
    completed = manager.start_job(job.job_id, background=False)
    elapsed_sec = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert completed.status == "COMPLETED"
    assert completed.processed_records == record_count
    assert completed.completed_batches == 10

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == record_count
        assert target_db.count_accounts(tgt) == record_count

    throughput = record_count / elapsed_sec
    peak_mb = peak_bytes / (1024 * 1024)
    assert throughput > 500, f"Throughput unexpectedly low: {throughput:.1f} rec/s"
    assert peak_mb < 256, f"Peak traced memory too high: {peak_mb:.2f} MB"

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id)
    assert validation["status"] == "PASSED"
