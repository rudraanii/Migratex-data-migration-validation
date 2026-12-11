import pytest

from src.validators.aggregate_validator import compare_aggregates


@pytest.mark.aggregate
def test_customer_and_status_counts_are_preserved(source_csv_df, target_csv_df):
    mismatches = compare_aggregates(source_csv_df, target_csv_df)
    assert not {"customer_count", "active_customers", "inactive_customers"} & set(mismatches)
