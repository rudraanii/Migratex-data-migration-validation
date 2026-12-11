import pytest

from src.validators.reconciliation_validator import compare_column_values


@pytest.mark.reconciliation
def test_unchanged_fields_match_for_every_customer(source_csv_df, target_csv_df):
    for field in ("total_orders", "total_spent", "registration_date"):
        assert not compare_column_values(source_csv_df, target_csv_df, field), f"Mismatched {field}"
