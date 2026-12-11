"""Regression tests verifying original file-based ETL and validator contracts remain intact."""

from __future__ import annotations

import pytest

from src.utils.data_generator import data_quality_summary
from src.validators.migration_validator import validate_dataframes


@pytest.mark.regression
def test_file_based_etl_summary_and_dataframe_validator_still_pass(source_csv_df, target_csv_df):
    summary = data_quality_summary(source_csv_df, target_csv_df)
    assert summary == {
        "total_records": 25,
        "null_violations": 0,
        "duplicate_customer_ids": 0,
        "duplicate_emails": 0,
        "invalid_emails": 0,
        "missing_records": 0,
        "extra_records": 0,
        "transformation_mismatches": 0,
    }

    validation = validate_dataframes(source_csv_df, target_csv_df)
    assert validation["status"] == "PASSED"
    assert all(validation["checks"].values())


@pytest.mark.regression
@pytest.mark.negative
def test_dataframe_validator_detects_legacy_negative_fixtures(source_csv_df, negative_loader):
    duplicate_res = validate_dataframes(source_csv_df, negative_loader("duplicate_customer.csv"))
    assert duplicate_res["status"] == "FAILED"
    assert duplicate_res["duplicate_count"] > 0

    missing_res = validate_dataframes(source_csv_df, negative_loader("missing_customer.csv"))
    assert missing_res["status"] == "FAILED"
    assert missing_res["missing_count"] > 0

    null_email_res = validate_dataframes(source_csv_df, negative_loader("null_email.csv"))
    assert null_email_res["status"] == "FAILED"
    assert null_email_res["data_quality_errors"] > 0
