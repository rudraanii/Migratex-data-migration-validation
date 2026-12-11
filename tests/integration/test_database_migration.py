"""Integration tests for end-to-end source-to-target database migration and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.database import source_db, target_db
from src.orchestrator.job_manager import JobManager
from src.reporting.report_generator import ReportGenerator
from src.reporting.signoff_manager import SignoffManager
from src.validators.migration_validator import validate_database_migration


@pytest.mark.integration
def test_csv_seeded_database_to_database_migration_and_validation(isolated_db_manager, tmp_path: Path):
    with isolated_db_manager.legacy_session() as src:
        seeded = source_db.seed_from_csv(src, Path("data/source/customers_source.csv"))
        assert seeded == 25
        assert source_db.count_accounts(src) == 25

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=10)
    assert job.job_id == "MIG-001"
    assert job.total_records == 25
    assert job.total_batches == 3
    assert job.status == "CREATED"

    completed = manager.start_job(job.job_id, background=False)
    assert completed.status == "COMPLETED"
    assert completed.completed_batches == 3
    assert completed.processed_records == 25
    assert completed.checkpoint is not None
    assert completed.checkpoint.last_completed_batch == 3

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 25
        assert target_db.count_accounts(tgt) == 25

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id, persist=True)
    assert validation["status"] == "PASSED"
    assert validation["source_count"] == 25
    assert validation["target_count"] == 25
    assert validation["missing_count"] == 0
    assert validation["extra_count"] == 0
    assert validation["duplicate_count"] == 0
    assert validation["schema_mismatches"] == 0
    assert validation["transformation_mismatches"] == 0
    assert validation["referential_integrity_errors"] == 0

    report_gen = ReportGenerator(db_manager=isolated_db_manager, output_dir=tmp_path / "reports")
    paths = report_gen.write_reports(job.job_id)
    assert paths["json"].exists()
    assert paths["html"].exists()
    assert "Ready for sign-off" in paths["html"].read_text(encoding="utf-8") or "READY_FOR_SIGNOFF" in paths["html"].read_text(encoding="utf-8")

    signoff_mgr = SignoffManager(db_manager=isolated_db_manager)
    approval = signoff_mgr.submit_signoff(
        job.job_id,
        decision="APPROVED",
        reviewer="qa-lead@migratex.local",
        comments="All mandatory checks passed.",
    )
    assert approval["decision"] == "APPROVED"


@pytest.mark.integration
def test_validation_detects_missing_and_corrupted_target_records(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_from_csv(src, Path("data/source/customers_source.csv"))

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=25)
    manager.start_job(job.job_id, background=False)

    # Corrupt target: remove one account and one customer to verify independent validation catches it
    with isolated_db_manager.modern_session() as tgt:
        from src.database.models import ModernAccount, ModernCustomer

        tgt.query(ModernAccount).filter(ModernAccount.customer_id == 1001).delete()
        tgt.query(ModernCustomer).filter(ModernCustomer.customer_id == 1001).delete()
        tgt.commit()

    validation = validate_database_migration(isolated_db_manager, job_id=job.job_id, persist=True)
    assert validation["status"] == "FAILED"
    assert validation["missing_count"] == 1
    assert validation["referential_integrity_errors"] >= 1

    signoff_mgr = SignoffManager(db_manager=isolated_db_manager)
    with pytest.raises(ValueError, match="mandatory validation checks have not PASSED"):
        signoff_mgr.submit_signoff(job.job_id, decision="APPROVED", reviewer="qa-lead")
