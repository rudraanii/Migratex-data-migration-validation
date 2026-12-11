"""Unit tests for SHA256 checksum hashing, metadata exclusion, and per-record failure diagnosis."""

from __future__ import annotations

import pandas as pd
import pytest

from src.database.models import LegacyAccount, LegacyCustomer
from src.database.target_db import (
    transform_legacy_account_to_modern,
    transform_legacy_customer_to_modern,
)
from src.validators.checksum_validator import (
    ACCOUNT_CHECKSUM_COLUMNS,
    CUSTOMER_CHECKSUM_COLUMNS,
    CUSTOMER_FLOAT_COLUMNS,
    hash_row,
    validate_account_checksums,
    validate_customer_checksums,
)


@pytest.mark.unit
def test_checksum_hash_ignores_job_metadata_and_formats_floats():
    legacy = LegacyCustomer(
        customer_id=1001,
        first_name="John",
        last_name="Doe",
        email_address="john@example.com",
        phone="+8801712345678",
        date_of_birth="1990-04-12",
        country_code="BD",
        customer_status="active",
        registration_date="2024-01-15",
        total_orders=5,
        total_spent=1250.5,
    )
    row_job1 = transform_legacy_customer_to_modern(legacy, job_id="MIG-001")
    row_job2 = transform_legacy_customer_to_modern(legacy, job_id="MIG-999")
    row_job2["total_spent"] = "1250.50"

    h1 = hash_row(row_job1, CUSTOMER_CHECKSUM_COLUMNS, float_columns=CUSTOMER_FLOAT_COLUMNS)
    h2 = hash_row(row_job2, CUSTOMER_CHECKSUM_COLUMNS, float_columns=CUSTOMER_FLOAT_COLUMNS)
    assert h1 == h2

    # Mutating a domain field must change the SHA256 digest
    row_job2["birth_date"] = "1990-04-13"
    h3 = hash_row(row_job2, CUSTOMER_CHECKSUM_COLUMNS, float_columns=CUSTOMER_FLOAT_COLUMNS)
    assert h1 != h3


@pytest.mark.unit
def test_account_and_customer_checksum_validators_detect_mismatches():
    c1 = LegacyCustomer(
        customer_id=1,
        first_name="A",
        last_name="B",
        email_address="a@b.com",
        phone="123",
        date_of_birth="1990-01-01",
        country_code="US",
        customer_status="active",
        registration_date="2024-01-01",
        total_orders=1,
        total_spent=10.0,
    )
    a1 = LegacyAccount(
        account_id=11,
        customer_id=1,
        account_number="ACCT-1",
        account_type="savings",
        balance=500.0,
        account_status="active",
        opened_date="2024-01-01",
    )

    tgt_c = pd.DataFrame([transform_legacy_customer_to_modern(c1)])
    tgt_a = pd.DataFrame([transform_legacy_account_to_modern(a1)])
    assert validate_customer_checksums([c1], tgt_c)["mismatch_count"] == 0
    assert validate_account_checksums([a1], tgt_a)["mismatch_count"] == 0

    tgt_a.loc[0, "balance"] = 500.01
    acct_res = validate_account_checksums([a1], tgt_a)
    assert acct_res["mismatch_count"] == 1
    assert acct_res["mismatched_ids"] == [11]
    assert acct_res["source_digest"] != acct_res["target_digest"]
