"""Integration tests for transaction rollback, real data IntegrityError, snapshots, locking, and validation failures."""

from __future__ import annotations

import json
import threading

import pandas as pd
import pytest

from src.database import source_db, target_db
from src.database.models import (
    LegacyAccount,
    LegacyCustomer,
    ModernAccount,
    ModernCustomer,
)
from src.orchestrator.job_manager import JobManager
from src.reporting.report_generator import ReportGenerator
from src.validators.migration_validator import (
    validate_database_migration,
    validate_dataframes,
)


@pytest.mark.integration
def test_real_transaction_rollback_when_account_upsert_fails(isolated_db_manager, monkeypatch):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 40, start_id=1001, generate_accounts=True)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=20, max_retries=0)

    original_upsert_accounts = target_db.upsert_accounts_batch
    call_counter = {"count": 0}

    def fail_on_second_batch_accounts(session, account_dicts, *, commit=False):
        call_counter["count"] += 1
        if call_counter["count"] == 2:
            raise RuntimeError("Simulated account upsert failure after customer write")
        return original_upsert_accounts(session, account_dicts, commit=commit)

    monkeypatch.setattr(target_db, "upsert_accounts_batch", fail_on_second_batch_accounts)

    failed = manager.start_job(job.job_id, background=False)
    assert failed.status == "FAILED"
    assert failed.completed_batches == 1
    assert failed.failed_batches == 1

    # Batch 1 (1001..1020) must remain intact; batch 2 customers (1021..1040) must be rolled back
    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 20
        assert target_db.count_accounts(tgt) == 20
        migrated_ids = {c.customer_id for c in tgt.query(ModernCustomer).all()}
        assert migrated_ids == set(range(1001, 1021))


@pytest.mark.integration
def test_real_data_failure_case_insensitive_duplicate_email_without_injector(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        src.add_all(
            [
                LegacyCustomer(
                    customer_id=1001,
                    first_name="Alice",
                    last_name="One",
                    email_address="ALICE@EXAMPLE.COM",
                    phone="+12125550101",
                    date_of_birth="1990-01-01",
                    country_code="US",
                    customer_status="active",
                    registration_date="2024-01-01",
                    total_orders=2,
                    total_spent=100.0,
                ),
                LegacyCustomer(
                    customer_id=1002,
                    first_name="Alice",
                    last_name="Two",
                    email_address="alice@example.com",
                    phone="+12125550102",
                    date_of_birth="1992-02-02",
                    country_code="US",
                    customer_status="active",
                    registration_date="2024-01-02",
                    total_orders=3,
                    total_spent=200.0,
                ),
            ]
        )
        src.commit()

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=10, max_retries=2)

    failed = manager.start_job(job.job_id, background=False)
    assert failed.status == "FAILED"
    assert failed.retry_count == 0
    assert failed.batches[0].status == "FAILED"
    assert "IntegrityError" in (failed.batches[0].error_type or "")

    # Target must contain zero partial data
    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 0
        assert target_db.count_accounts(tgt) == 0

    # Diagnose helper pinpoints customer 1002 (the colliding row) with original payload
    assert len(failed.failed_records) == 1
    bad = failed.failed_records[0]
    assert bad.customer_id == 1002
    assert "IntegrityError" in bad.error_type
    payload = json.loads(bad.payload_json or "{}")
    assert payload["customer_id"] == 1002
    assert payload["email_address"] == "alice@example.com"


@pytest.mark.integration
def test_full_job_rollback_restores_preexisting_records_and_is_idempotent(isolated_db_manager):
    # Pre-populate target with customer 1001 and account 10011 belonging to an earlier state
    with isolated_db_manager.modern_session() as tgt:
        tgt.add(
            ModernCustomer(
                customer_id=1001,
                full_name="Preexisting Customer",
                email="preexisting.1001@example.com",
                phone="+10000000000",
                birth_date="1980-01-01",
                country="Canada",
                status="INACTIVE",
                registration_date="2018-05-05",
                total_orders=99,
                total_spent=9999.00,
                customer_tier="PLATINUM",
                migrated_job_id="PRIOR-JOB",
            )
        )
        tgt.add(
            ModernAccount(
                account_id=10011,
                customer_id=1001,
                account_number="ACCT-PRE-1001",
                account_type="ENTERPRISE",
                balance=5555.55,
                status="INACTIVE",
                opened_date="2018-05-05",
                migrated_job_id="PRIOR-JOB",
            )
        )
        tgt.commit()

    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 5, start_id=1001, generate_accounts=True)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=3)
    completed = manager.start_job(job.job_id, background=False)
    assert completed.status == "COMPLETED"

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 5
        overwritten = tgt.get(ModernCustomer, 1001)
        assert overwritten is not None
        assert overwritten.email == "user.1001@example.com"
        assert overwritten.migrated_job_id == job.job_id

    # Rollback must delete 1002..1005 and restore 1001 + 10011 to their original values
    rollback_1 = manager.rollback_job(job.job_id)
    assert rollback_1["status"] == "ROLLED_BACK"
    assert rollback_1["deleted_customers"] == 4
    assert rollback_1["deleted_accounts"] == 4
    assert rollback_1["restored_customers"] == 1
    assert rollback_1["restored_accounts"] == 1

    # Running rollback a second time must be idempotent
    rollback_2 = manager.rollback_job(job.job_id)
    assert rollback_2["status"] == "ROLLED_BACK"
    assert rollback_2["deleted_customers"] == 0
    assert rollback_2["deleted_accounts"] == 0

    with isolated_db_manager.modern_session() as tgt:
        assert target_db.count_customers(tgt) == 1
        assert target_db.count_accounts(tgt) == 1
        restored_cust = tgt.get(ModernCustomer, 1001)
        assert restored_cust is not None
        assert restored_cust.full_name == "Preexisting Customer"
        assert restored_cust.email == "preexisting.1001@example.com"
        assert restored_cust.total_orders == 99
        assert restored_cust.customer_tier == "PLATINUM"
        assert restored_cust.migrated_job_id == "PRIOR-JOB"

        restored_acct = tgt.get(ModernAccount, 10011)
        assert restored_acct is not None
        assert restored_acct.account_number == "ACCT-PRE-1001"
        assert restored_acct.balance == pytest.approx(5555.55)
        assert restored_acct.migrated_job_id == "PRIOR-JOB"


@pytest.mark.integration
def test_rollback_refused_while_worker_alive_and_double_start_refused(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 20, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    second_manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=10)

    worker_inside = threading.Event()
    release_worker = threading.Event()

    def hold_worker(_jid: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 1:
            worker_inside.set()
            release_worker.wait(timeout=10.0)

    manager.start_job(job.job_id, background=True, fault_injector=hold_worker)
    assert worker_inside.wait(timeout=5.0)

    # Double start refused both on same JobManager and across separate JobManager instances
    with pytest.raises(ValueError, match="already running"):
        manager.start_job(job.job_id, background=True)
    with pytest.raises(ValueError, match="already running"):
        second_manager.start_job(job.job_id, background=True)

    # Rollback refused while worker stays alive past join timeout
    with pytest.raises(ValueError, match="still alive"):
        manager.rollback_job(job.job_id, worker_join_timeout=0.05)
    assert manager.get_job(job.job_id).status == "RUNNING"

    release_worker.set()
    paused_or_done = manager.wait_for_job(job.job_id, timeout=10.0)
    assert paused_or_done.status == "PAUSED"
    resumed = manager.resume_job(job.job_id, background=False)
    assert resumed.status == "COMPLETED"
    assert resumed.processed_records == 20


@pytest.mark.integration
def test_validation_failure_types_missing_extra_checksum_and_duplicates(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 5, start_id=1001, generate_accounts=True)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=5)
    manager.start_job(job.job_id, background=False)

    clean_val = validate_database_migration(isolated_db_manager, job_id=job.job_id, persist=True)
    assert clean_val["status"] == "PASSED"
    assert clean_val["checks"]["checksum_validation"] is True
    assert clean_val["checksum_mismatches"] == 0
    assert (
        clean_val["details"]["checksums"]["customers"]["source_digest"]
        == clean_val["details"]["checksums"]["customers"]["target_digest"]
    )
    assert (
        clean_val["details"]["checksums"]["accounts"]["source_digest"]
        == clean_val["details"]["checksums"]["accounts"]["target_digest"]
    )

    # 1. Missing account + missing customer + extra customer
    with isolated_db_manager.modern_session() as tgt:
        tgt.query(ModernAccount).filter(ModernAccount.account_id == 10021).delete()
        tgt.query(ModernCustomer).filter(ModernCustomer.customer_id == 1002).delete()
        tgt.add(
            ModernCustomer(
                customer_id=9999,
                full_name="Extra User",
                email="extra.9999@example.com",
                phone="+19999999999",
                birth_date="1995-01-01",
                country="United States",
                status="ACTIVE",
                registration_date="2024-01-01",
                total_orders=1,
                total_spent=50.0,
                customer_tier="BRONZE",
            )
        )
        tgt.commit()

    recon_fail = validate_database_migration(isolated_db_manager, job_id=job.job_id, persist=True)
    assert recon_fail["status"] == "FAILED"
    assert recon_fail["missing_count"] == 1
    assert recon_fail["missing_account_count"] == 1
    assert recon_fail["extra_count"] == 1
    assert recon_fail["details"]["missing_customer_ids"] == [1002]
    assert recon_fail["details"]["missing_account_ids"] == [10021]
    assert recon_fail["details"]["extra_customer_ids"] == [9999]
    assert recon_fail["checks"]["record_reconciliation"] is False

    # 2. Restore clean state, then mutate birth_date & account balance -> caught by checksum
    manager2 = JobManager(db_manager=isolated_db_manager)
    with isolated_db_manager.modern_session() as tgt:
        tgt.query(ModernCustomer).filter(ModernCustomer.customer_id == 9999).delete()
        tgt.commit()
    job2 = manager2.create_job(batch_size=5)
    manager2.start_job(job2.job_id, background=False)

    with isolated_db_manager.modern_session() as tgt:
        cust_1003 = tgt.get(ModernCustomer, 1003)
        assert cust_1003 is not None
        cust_1003.birth_date = "1900-01-01"
        acct_10041 = tgt.get(ModernAccount, 10041)
        assert acct_10041 is not None
        acct_10041.balance = 987654.32
        tgt.commit()

    checksum_fail = validate_database_migration(isolated_db_manager, job_id=job2.job_id, persist=True)
    assert checksum_fail["status"] == "FAILED"
    assert checksum_fail["checks"]["checksum_validation"] is False
    assert checksum_fail["checksum_mismatches"] == 2
    assert checksum_fail["details"]["checksums"]["customers"]["mismatched_ids"] == [1003]
    assert checksum_fail["details"]["checksums"]["accounts"]["mismatched_ids"] == [10041]
    assert (
        checksum_fail["details"]["checksums"]["customers"]["source_digest"]
        != checksum_fail["details"]["checksums"]["customers"]["target_digest"]
    )

    html = ReportGenerator(db_manager=isolated_db_manager).render_html(
        ReportGenerator(db_manager=isolated_db_manager).generate_summary(job2.job_id)
    )
    assert "SHA256 Checksum Proof" in html
    assert "Result: FAIL" in html

    # 3. Duplicates validated at DataFrame level
    with isolated_db_manager.legacy_session() as src:
        src_df = source_db.fetch_all_customers_df(src, normalize_source_names=True)
    with isolated_db_manager.modern_session() as tgt:
        tgt_df = target_db.fetch_all_customers_df(tgt)
    dup_df = pd.concat([tgt_df, tgt_df.iloc[[0]]], ignore_index=True)
    dup_val = validate_dataframes(src_df, dup_df)
    assert dup_val["status"] == "FAILED"
    assert dup_val["duplicate_count"] > 0
    assert dup_val["checks"]["duplicate_detection"] is False


@pytest.mark.integration
def test_failed_records_count_resets_after_retry_succeeds(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 40, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=20, max_retries=0)

    def fail_batch2(_jid: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 2:
            raise RuntimeError("Transient outage")

    failed = manager.start_job(job.job_id, background=False, fault_injector=fail_batch2)
    assert failed.status == "FAILED"
    assert failed.failed_records_count == 1

    recovered = manager.retry_failed_batches(job.job_id, background=False)
    assert recovered.status == "COMPLETED"
    assert recovered.failed_records_count == 0
