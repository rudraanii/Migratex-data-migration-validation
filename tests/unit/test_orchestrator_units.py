"""Unit tests for orchestrator retry policy, checkpoints, transformations, and referential integrity."""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from src.database import source_db, target_db
from src.database.models import LegacyAccount, LegacyCustomer
from src.orchestrator.checkpoint_manager import CheckpointManager
from src.orchestrator.retry_manager import (
    NonRecoverableMigrationError,
    RecoverableMigrationError,
    RetryManager,
    RetryPolicy,
    is_recoverable_error,
)
from src.validators.referential_integrity import (
    assert_referential_integrity,
    find_missing_account_relationships,
    find_orphan_accounts,
)


@pytest.mark.unit
def test_retry_manager_classifies_recoverable_and_non_recoverable_errors():
    assert is_recoverable_error(RecoverableMigrationError("timeout")) is True
    assert is_recoverable_error(TimeoutError("db timed out")) is True
    assert is_recoverable_error(OperationalError("stmt", {}, Exception("database is locked"))) is True

    assert is_recoverable_error(NonRecoverableMigrationError("bad schema")) is False
    assert is_recoverable_error(ValueError("invalid field")) is False
    assert is_recoverable_error(IntegrityError("stmt", {}, Exception("UNIQUE constraint failed"))) is False
    assert is_recoverable_error(OperationalError("stmt", {}, Exception("no such table: x"))) is False


@pytest.mark.unit
def test_retry_manager_backoff_budget():
    mgr = RetryManager(RetryPolicy(max_retries=2, backoff_seconds=0.1, backoff_multiplier=2.0))
    assert mgr.can_retry(0, TimeoutError("transient")) is True
    assert mgr.can_retry(1, TimeoutError("transient")) is True
    assert mgr.can_retry(2, TimeoutError("transient")) is False
    assert mgr.can_retry(0, ValueError("permanent")) is False
    assert mgr.delay_for_attempt(0) == pytest.approx(0.1)
    assert mgr.delay_for_attempt(1) == pytest.approx(0.2)


@pytest.mark.unit
def test_transform_legacy_customer_and_account_mapping():
    legacy_customer = LegacyCustomer(
        customer_id=1001,
        first_name=" John ",
        last_name=" Doe",
        email_address=" JOHN.DOE@EXAMPLE.COM ",
        phone="+880 1712-345678",
        date_of_birth="1990-04-12",
        country_code="BD",
        customer_status="active",
        registration_date="2024-01-15",
        total_orders=5,
        total_spent=1500.00,
    )
    modern = target_db.transform_legacy_customer_to_modern(legacy_customer, job_id="MIG-001")
    assert modern["full_name"] == "John Doe"
    assert modern["email"] == "john.doe@example.com"
    assert modern["phone"] == "+8801712345678"
    assert modern["country"] == "Bangladesh"
    assert modern["status"] == "ACTIVE"
    assert modern["customer_tier"] == "GOLD"
    assert modern["migrated_job_id"] == "MIG-001"

    legacy_account = LegacyAccount(
        account_id=10011,
        customer_id=1001,
        account_number="ACCT-0001001-01",
        account_type="savings",
        balance=625.0,
        account_status="active",
        opened_date="2024-01-15",
    )
    modern_acct = target_db.transform_legacy_account_to_modern(legacy_account, job_id="MIG-001")
    assert modern_acct["account_type"] == "SAVINGS"
    assert modern_acct["status"] == "ACTIVE"


@pytest.mark.unit
def test_checkpoint_manager_tracks_and_resets(isolated_db_manager):
    with isolated_db_manager.metadata_session() as meta:
        from src.database.models import MigrationJob

        meta.add(MigrationJob(job_id="MIG-001", batch_size=10))
        meta.commit()

        CheckpointManager.initialize_checkpoint(meta, "MIG-001")
        cp = CheckpointManager.save_checkpoint(
            meta, "MIG-001", batch_number=2, last_customer_id=1020, committed_delta=20
        )
        meta.commit()
        assert cp.last_completed_batch == 2
        assert cp.last_customer_id == 1020
        assert cp.total_committed == 20

        CheckpointManager.reset_checkpoint(meta, "MIG-001")
        meta.commit()
        refreshed = CheckpointManager.get_checkpoint(meta, "MIG-001")
        assert refreshed is not None
        assert refreshed.last_completed_batch == 0
        assert refreshed.total_committed == 0


@pytest.mark.unit
def test_referential_integrity_detects_orphans_and_missing_accounts():
    customers = pd.DataFrame([{"customer_id": 1001}, {"customer_id": 1002}])
    src_accounts = pd.DataFrame([{"account_id": 10, "customer_id": 1001}, {"account_id": 20, "customer_id": 1002}])
    tgt_accounts = pd.DataFrame([{"account_id": 10, "customer_id": 1001}, {"account_id": 99, "customer_id": 9999}])

    assert find_orphan_accounts(customers, tgt_accounts) == [99]
    assert find_missing_account_relationships(src_accounts, tgt_accounts) == {20}
    with pytest.raises(AssertionError, match="Referential integrity violations"):
        assert_referential_integrity(src_accounts, customers, tgt_accounts)


@pytest.mark.unit
def test_source_batch_partitioning_validation(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        with pytest.raises(ValueError, match="positive integer"):
            source_db.get_customer_id_batches(src, 0)
